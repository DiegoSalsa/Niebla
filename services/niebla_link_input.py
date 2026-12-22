# SPDX-License-Identifier: MIT
"""Shared pointer routing, keyboard handover and native Wayland input sessions."""
import math
from queue import Empty, Full, Queue
import select
from threading import Event, RLock, Thread
from time import monotonic

from gi.repository import GLib

import niebla_core as core
from niebla_link_ei import EI
from niebla_link_layout import Rect, bounds, screens
from niebla_link_live import CONTROL
from niebla_link_portal import Portal, CAPTURE, REMOTE, SESSION

# Linux evdev keyboard codes for the deliberately uncommon active-capture shortcuts.
MODIFIERS = ({29, 97}, {56, 100}, {42, 54})
KEY_ESCAPE, KEY_SPACE = 1, 57
MAX_BATCH = 128


def number(value, maximum=65536):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= maximum


def validate_events(value):
    if not isinstance(value, list) or not 0 < len(value) <= MAX_BATCH:
        raise ValueError("Lote de entrada inválido.")
    for item in value:
        if not isinstance(item, list) or len(item) != 3:
            raise ValueError("Evento de entrada inválido.")
        kind, a, b = item
        if kind == "absolute" and number(a) and number(b):
            continue
        if kind == "key" and type(a) is int and 1 <= a <= 767 and type(b) is bool:
            continue
        if kind == "button" and type(a) is int and 0x110 <= a <= 0x11f and type(b) is bool:
            continue
        if kind == "scroll" and number(a, 4096) and number(b, 4096):
            continue
        if kind == "discrete" and all(type(v) is int and abs(v) <= 12000 for v in (a, b)):
            continue
        if kind in ("scroll_stop", "scroll_cancel") and type(a) is bool and type(b) is bool:
            continue
        raise ValueError("Evento de entrada fuera del rango permitido.")
    return value


class NativeInput:
    """Both portal sessions and their EIS clients live on one dedicated thread."""
    def __init__(self, owner, directory, persistent):
        self.owner = owner
        self.path = directory / "input-portal.json"
        self.persistent = persistent
        self.closed = Event()
        self.dirty = Event()
        self.commands = Queue(maxsize=128)
        self.thread = Thread(target=self.run, daemon=True, name="link-wayland")
        self.portal = self.capture = self.sender = None
        self.capture_session = None
        self.activation = None
        self.armed = False
        self.expected_disable = False
        self.changed_zones = False
        self.native_zones = ()
        self.zone_set = 0
        self.barriers = {}
        self.injection = None

    def start(self):
        self.thread.start()

    def stop(self):
        self.closed.set()

    def post(self, *command):
        if self.closed.is_set():
            return False
        try:
            self.commands.put_nowait(command)
        except Full:
            self.stop()
            return False
        return True

    def signal(self, name, args):
        if name == "Closed":
            self.stop()
            return
        session, info = args
        if session != self.capture_session:
            return
        if name == "Activated":
            self.activation = info.get("activation_id")
            self.owner.activated(self.activation, self.barriers.get(info.get("barrier_id")), info.get("cursor_position"))
        elif name == "Deactivated":
            # Ignore stale deactivations after a newer activation.
            if self.activation == info.get("activation_id"):
                self.activation = None
                self.owner.deactivated()
        elif name == "ZonesChanged":
            self.owner.recover_local()
            self.changed_zones = True
            self.dirty.set()
        elif name == "Disabled":
            if self.expected_disable:
                self.expected_disable = False
            else:
                self.armed = False
                self.owner.deactivated()
                self.stop()  # compositor revoked/disabled it; require reauthorization

    def read_zones(self):
        reply = self.portal.zones(self.capture_session)
        self.native_zones = screens([Rect(x, y, width, height).as_dict() for width, height, x, y in reply.get("zones", [])])
        self.zone_set = reply["zone_set"]
        self.owner.geometry(self.native_zones)

    def disarm(self):
        if self.armed:
            self.expected_disable = True
            self.portal.disable(self.capture_session)
            self.armed = False
            self.owner.barrier_status(False)

    def configure(self):
        if self.activation is not None:
            self.owner.release()
            self.release_capture(self.activation, None)
        self.disarm()
        if self.changed_zones:
            self.changed_zones = False
            self.read_zones()
        proposed = self.owner.barriers() if self.injection is None else {}
        if not proposed:
            self.barriers = {}
            self.owner.barrier_status(False)
            return
        failed = self.portal.barriers(self.capture_session, {ident: entry[2] for ident, entry in proposed.items()}, self.zone_set)
        self.barriers = {ident: entry for ident, entry in proposed.items() if ident not in failed}
        if self.armed and not self.barriers:
            self.disarm()
        if self.barriers:
            self.portal.enable(self.capture_session)
            self.armed = True
        self.owner.barrier_status(bool(self.barriers))

    def release_capture(self, activation, cursor):
        if self.activation == activation and activation is not None:
            try:
                self.portal.release(self.capture_session, activation, cursor)
            except GLib.Error:
                self.stop()  # closing the portal session releases the compositor
            self.activation = None

    def position_for_sender(self, x, y):
        regions = self.sender.regions()
        if not regions:
            raise RuntimeError("El portal no anunció regiones de emulación absoluta.")
        local, remote = bounds(self.native_zones), bounds(regions)
        x, y = x - local.x + remote.x, y - local.y + remote.y
        if not any(rect.contains(x, y) for rect in regions):
            raise ValueError("El cursor está fuera de las regiones autorizadas.")
        return x, y

    def handle(self, command):
        name, *args = command
        if name == "release":
            self.release_capture(*args)
        elif name == "begin":
            peer, generation, position = args
            if not self.owner.injection_allowed(peer, generation):
                return
            self.disarm()
            if self.injection is not None:
                self.sender.end()
            self.sender.begin()
            self.injection = (peer, generation)
            x, y = self.position_for_sender(*position)
            self.sender.emit([["absolute", x, y]])
        elif name == "events":
            peer, generation, events = args
            if self.injection != (peer, generation) or not self.owner.injection_allowed(peer, generation):
                return
            batch = [[kind, *self.position_for_sender(a, b)] if kind == "absolute" else [kind, a, b]
                     for kind, a, b in events]
            self.sender.emit(batch)
        elif name == "end":
            if self.injection == tuple(args):
                self.sender.end()
                self.injection = None
                self.dirty.set()

    def run(self):
        message = ""
        try:
            self.portal = Portal(self.closed)
            saved = core.read_json(self.path, {}) if self.persistent else {}
            if not isinstance(saved, dict):
                saved = {}
            self.capture_session, capture_token = self.portal.session(CAPTURE, self.persistent, saved.get("capture"))
            self.portal.watch(CAPTURE, None, self.signal)
            self.portal.watch(SESSION, "Closed", self.signal, self.capture_session)
            self.capture = EI(self.portal.eis(CAPTURE, self.capture_session), False)
            remote, remote_token = self.portal.session(REMOTE, self.persistent, saved.get("remote"))
            self.portal.watch(SESSION, "Closed", self.signal, remote)
            self.sender = EI(self.portal.eis(REMOTE, remote), True)
            if self.persistent:
                core.write_json(self.path, {"capture": capture_token, "remote": remote_token})
            self.read_zones()
            deadline = monotonic() + 5
            while not self.closed.is_set() and not self.sender.ready and monotonic() < deadline:
                self.portal.pump()
                self.pump_ei(0.05)
            if self.closed.is_set():
                return
            if not self.sender.ready or not self.sender.regions():
                raise RuntimeError("El compositor no ofrece emulación absoluta de puntero, teclado y botones.")
            self.owner.native_ready()
            self.dirty.set()
            while not self.closed.is_set():
                self.portal.pump()
                for _ in range(128):
                    try:
                        command = self.commands.get_nowait()
                    except Empty:
                        break
                    self.handle(command)
                if self.injection and not self.owner.injection_allowed(*self.injection):
                    self.sender.end()
                    self.injection = None
                    self.dirty.set()
                if self.dirty.is_set():
                    self.dirty.clear()
                    self.configure()
                self.pump_ei(0.008 if self.activation is not None or self.injection is not None else 0.03)
        except (OSError, RuntimeError, ValueError, KeyError, GLib.Error) as error:
            message = str(error)
        finally:
            self.closed.set()
            try:
                if self.sender:
                    self.sender.close()
                if self.capture:
                    self.capture.close()
            finally:
                try:
                    if self.portal:
                        self.portal.close()
                finally:
                    self.owner.native_closed(self, message)

    def pump_ei(self, timeout):
        contexts = [self.capture, self.sender]
        ready, _, _ = select.select([item.fd for item in contexts], [], [], timeout)
        for item in contexts:
            if item.fd not in ready:
                continue
            for event in item.read():
                if event[0] == "frame" and item is self.capture:
                    self.owner.captured(event[1], event[2])
                elif event[0] == "device_lost" and item is self.sender and self.injection and not item.ready:
                    raise RuntimeError("El compositor retiró un dispositivo remoto.")


class Input:
    def __init__(self, layout, directory, authorize, failed, backend=NativeInput):
        self.layout, self.directory, self.authorize, self.failed = layout, directory, authorize, failed
        self.backend = backend
        self.lock = RLock()
        self.peers = set()
        self.channels = {}
        self.ready_peers = set()
        self.native = None
        self.ready = False
        self.error = ""
        self.armed = False
        self.outgoing = None
        self.incoming = None
        self.generation = 0
        self.activation = None
        self.point = None
        self.last_local = None
        self.keys = set()
        self.absolute = None

    def enable(self, peers, automatic=False, retry=False):
        with self.lock:
            self.peers = set(peers)
            if retry:
                self.error = ""
            if not self.peers:
                self.release()
                self.end_incoming()
                if self.native:
                    self.native.stop()
                if not automatic:
                    (self.directory / "input-portal.json").unlink(missing_ok=True)
                return
            if (self.native is None or not self.native.thread.is_alive()) and not self.error:
                self.ready = False
                self.native = self.backend(self, self.directory, automatic)
                self.native.start()

    def geometry(self, rectangles):
        with self.lock:
            self.layout.update(self.layout.own_id, rectangles)
            for channel in self.channels.values():
                self.hello(channel)

    def native_ready(self):
        with self.lock:
            self.ready = True
            self.error = ""

    def native_closed(self, backend, message):
        with self.lock:
            if backend is not self.native:
                return
            self.ready = self.armed = False
            self.release()
            self.end_incoming()
            if self.peers:
                self.error = message or "El compositor cerró la sesión de periféricos."
            channels = tuple(self.channels.values())
        for channel in channels:
            channel.close()
        if message:
            self.failed(message)

    def hello(self, channel):
        rectangles = self.layout.geometry.get(self.layout.own_id, ())
        if rectangles:
            channel.send({"kind": "hello", "screens": [rect.as_dict() for rect in rectangles]})

    def connect(self, peer, channel):
        with self.lock:
            self.channels[peer] = channel
            self.hello(channel)

    def disconnect(self, peer, channel):
        with self.lock:
            if self.channels.get(peer) is not channel:
                return
            self.channels.pop(peer, None)
            self.ready_peers.discard(peer)
            if self.outgoing == peer:
                self.release()
            if self.incoming == peer:
                self.end_incoming()
            self.refresh()

    def refresh(self):
        if self.native:
            self.native.dirty.set()

    def barrier_status(self, armed):
        with self.lock:
            self.armed = armed

    def barriers(self):
        with self.lock:
            return self.layout.barriers(self.ready_peers & self.peers) if self.incoming is None else {}

    def send(self, peer, message):
        channel = self.channels.get(peer)
        return bool(channel and channel.send(message))

    def activated(self, activation, barrier, cursor):
        with self.lock:
            if type(activation) is not int:
                if self.native:
                    self.native.stop()
                return
            self.activation = activation
            if (barrier is None or self.incoming is not None or barrier[0] not in self.ready_peers
                    or not isinstance(cursor, (tuple, list)) or len(cursor) != 2 or not all(number(v) for v in cursor)):
                self.release()
                return
            self.last_local = tuple(float(v) for v in cursor)
            peer, point = self.layout.enter(barrier, cursor)
            self.keys.clear()
            self.absolute = None
            self.switch(peer, point)

    def switch(self, peer, point):
        old = self.outgoing
        if old == peer:
            self.point = point
            return
        if old is not None:
            self.send(old, {"kind": "leave"})
        self.outgoing = None
        if peer == self.layout.own_id:
            self.release(point)
            return
        if peer not in self.ready_peers:
            self.release()
            return
        x, y = self.layout.native(peer, point)
        if not self.send(peer, {"kind": "enter", "position": [x, y]}):
            self.release()
            return
        self.outgoing, self.point = peer, point

    def release(self, point=None):
        with self.lock:
            if self.outgoing is not None:
                self.send(self.outgoing, {"kind": "leave"})
            activation = self.activation
            self.outgoing = self.activation = self.point = self.absolute = None
            self.keys.clear()
            if activation is not None and self.native:
                cursor = self.last_local
                if point is not None:
                    cursor = self.layout.native(self.layout.own_id, point)
                if cursor is not None and self.layout.geometry.get(self.layout.own_id):
                    local = self.layout.geometry[self.layout.own_id]
                    cursor = min((rect.clamp(*cursor) for rect in local), key=lambda xy: (xy[0]-cursor[0])**2 + (xy[1]-cursor[1])**2)
                self.native.post("release", activation, cursor)

    def deactivated(self):
        with self.lock:
            self.activation = None
            self.release()

    def captured(self, sequence, batch):
        with self.lock:
            if self.activation != sequence or self.outgoing is None:
                return
            pending = []

            def flush():
                if pending and self.outgoing is not None:
                    if not self.send(self.outgoing, {"kind": "events", "events": pending[:]}):
                        self.release()
                    pending.clear()

            for kind, a, b in batch:
                if self.outgoing is None:
                    break
                if kind == "key":
                    if b:
                        self.keys.add(a)
                    else:
                        self.keys.discard(a)
                    if b and a in (KEY_ESCAPE, KEY_SPACE) and all(self.keys & group for group in MODIFIERS):
                        flush()
                        if self.outgoing is None:
                            break
                        if a == KEY_ESCAPE:
                            self.release()
                        else:
                            order = [self.layout.own_id, *sorted(self.ready_peers)]
                            target = order[(order.index(self.outgoing) + 1) % len(order)]
                            self.switch(target, self.layout.center(target, self.ready_peers))
                        break
                if kind == "physical_absolute":
                    previous, self.absolute = self.absolute, (a, b)
                    if previous is None:
                        continue
                    kind, a, b = "motion", a - previous[0], b - previous[1]
                if kind == "motion":
                    if not number(a, 4096) or not number(b, 4096):
                        self.release()
                        return
                    target, point = self.layout.advance(self.outgoing, self.point, a, b, self.ready_peers)
                    if target != self.outgoing:
                        flush()
                        if self.outgoing is None:
                            break
                    self.switch(target, point)
                    if self.outgoing is None:
                        break
                    x, y = self.layout.native(self.outgoing, self.point)
                    event = ["absolute", x, y]
                else:
                    event = [kind, a, b]
                try:
                    validate_events([event])
                except ValueError:
                    self.release()
                    return
                if pending and event[0] == "absolute" and pending[-1][0] == "absolute":
                    pending[-1] = event
                else:
                    pending.append(event)
            flush()

    def injection_allowed(self, peer, generation):
        with self.lock:
            if self.incoming != peer or generation != self.generation or peer not in self.peers:
                return False
            try:
                self.authorize(peer)
                return True
            except (OSError, ValueError):
                return False

    def recover_local(self):
        with self.lock:
            self.release()
            if self.incoming is not None:
                self.send(self.incoming, {"kind": "deny"})
            self.end_incoming()

    def end_incoming(self):
        with self.lock:
            if self.incoming is not None and self.native:
                self.native.post("end", self.incoming, self.generation)
            self.incoming = None
            self.generation += 1
            self.refresh()

    def receive(self, peer, kind, data):
        if kind != CONTROL:
            raise ValueError("Canal de entrada inválido.")
        with self.lock:
            action = data.get("kind")
            if action == "hello":
                changed = self.layout.update(peer, screens(data.get("screens")))
                fresh = peer not in self.ready_peers
                self.ready_peers.add(peer)
                if changed or fresh:
                    self.release()
                    self.refresh()
            elif action == "enter":
                xy = data.get("position")
                if not isinstance(xy, list) or len(xy) != 2 or not all(number(item) for item in xy):
                    raise ValueError("Posición de entrada inválida.")
                if not self.ready or self.outgoing is not None or self.incoming not in (None, peer) or peer not in self.ready_peers:
                    self.send(peer, {"kind": "deny"})
                    return
                self.end_incoming()
                self.incoming = peer
                self.generation += 1
                if not self.native.post("begin", peer, self.generation, xy):
                    self.end_incoming()
                    self.send(peer, {"kind": "deny"})
            elif action == "events":
                events = validate_events(data.get("events"))
                if self.incoming == peer and not self.native.post("events", peer, self.generation, events):
                    self.end_incoming()
                    self.send(peer, {"kind": "deny"})
            elif action == "leave":
                if self.incoming == peer:
                    self.end_incoming()
            elif action == "deny":
                if self.outgoing == peer:
                    self.release()
            else:
                raise ValueError("Mensaje de periféricos desconocido.")
