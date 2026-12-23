# SPDX-License-Identifier: MIT
"""Consent-based remote desktop using the existing mutually authenticated Link."""
from base64 import b64encode
from collections import deque
import os
import secrets
import time
from threading import Event, RLock, Thread
from time import monotonic
import subprocess

from gi.repository import GLib, Gio

import niebla_core as core
import niebla_link_audio as audio
from niebla_link_input import validate_events
from niebla_link_portal import Portal, REMOTE, SESSION
import niebla_link_transport as net

SCREEN = "remoteScreen"
INPUT = "remoteInput"
AUDIO = "remoteAudio"
UNATTENDED = "remoteUnattended"
CAPS = {SCREEN, INPUT, AUDIO, UNATTENDED}
PROFILES = ((640, 5, 45), (960, 10, 60), (1600, 15, 75))
LEASE = 8
MAX_FRAME = 2 * 1024 * 1024
MAX_AUDIO = 48000 * 4 // 2


def lease_time():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def gst():
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    return Gst


def unlocked(portal):
    """Fail closed if the current desktop cannot report its lock state."""
    try:
        result = portal.connection.call_sync(
            "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
            "GetActive", None, GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, 1000, None)
        return not result.unpack()[0]
    except GLib.Error:
        return False


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise net.Rejected(400, "Valor de escritorio remoto inválido.")
    return value


def validate_poll(value):
    if not isinstance(value, dict):
        raise net.Rejected(400, "Solicitud inválida.")
    monitor = integer(value.get("monitor", 0), 0, 63)
    quality = integer(value.get("quality", 1), 0, len(PROFILES) - 1)
    events = value.get("events", [])
    if events:
        if not isinstance(events, list) or len(events) > 128:
            raise net.Rejected(400, "Demasiados eventos de entrada.")
        for event in events:
            if isinstance(event, list) and len(event) == 3 and event[0] == "keysym":
                if type(event[1]) is not int or not 0 < event[1] <= 0x0110FFFF or type(event[2]) is not bool:
                    raise net.Rejected(400, "Símbolo de teclado inválido.")
            else:
                validate_events([event])
        for kind, a, b in events:
            if kind not in ("absolute", "key", "keysym", "button", "scroll"):
                raise net.Rejected(400, "Evento no admitido por Remote.")
            if kind == "absolute" and not (0 <= a <= 1 and 0 <= b <= 1):
                raise net.Rejected(400, "Coordenadas fuera del monitor.")
    elif events != []:
        raise net.Rejected(400, "Eventos inválidos.")
    return monitor, quality, events


class Capture:
    def __init__(self, portal, session):
        self.portal, self.session = portal, session
        self.gst = gst()
        self.pipeline = self.sink = None
        self.fd = None

    def configure(self, node, size, quality):
        self.close()
        Gst = self.gst
        width, fps, jpeg_quality = PROFILES[quality]
        width = min(width, size[0])
        height = max(1, round(width * size[1] / size[0]))
        self.fd = self.portal.pipewire(self.session)
        self.pipeline = Gst.parse_launch(
            "pipewiresrc name=source do-timestamp=true ! queue leaky=downstream max-size-buffers=2 "
            "! videoconvert ! videoscale ! videorate drop-only=true "
            f"! video/x-raw,width={width},height={height},framerate={fps}/1 "
            f"! jpegenc quality={jpeg_quality} ! appsink name=frames max-buffers=1 drop=true sync=false")
        source = self.pipeline.get_by_name("source")
        source.set_property("fd", self.fd)
        source.set_property("path", str(node))
        self.sink = self.pipeline.get_by_name("frames")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("No se pudo iniciar PipeWire.")

    def sample(self):
        Gst = self.gst
        message = self.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if message is not None:
            raise RuntimeError("Se interrumpió la captura PipeWire.")
        sample = self.sink.emit("try-pull-sample", 0)
        if sample:
            buffer = sample.get_buffer()
            if buffer.get_size() <= MAX_FRAME:
                return buffer.extract_dup(0, buffer.get_size())
        return b""

    def close(self):
        if self.pipeline is not None:
            self.pipeline.set_state(self.gst.State.NULL)
            self.pipeline = self.sink = None
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None


class Sound:
    def __init__(self):
        Gst = self.gst = gst()
        sink = audio.pactl("get-default-sink").strip()
        self.pipeline = Gst.parse_launch(
            "pulsesrc name=source ! audioconvert ! audioresample "
            "! audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved "
            "! appsink name=audio max-buffers=12 drop=true sync=false")
        self.pipeline.get_by_name("source").set_property("device", sink + ".monitor")
        self.sink = self.pipeline.get_by_name("audio")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.close()
            raise RuntimeError("No se pudo capturar la salida de audio.")

    def sample(self):
        chunks = []
        for _ in range(12):
            sample = self.sink.emit("try-pull-sample", 0)
            if not sample:
                break
            buffer = sample.get_buffer()
            if buffer.get_size() <= MAX_AUDIO:
                chunks.append(buffer.extract_dup(0, buffer.get_size()))
        return b"".join(chunks)[-MAX_AUDIO:]

    def close(self):
        self.pipeline.set_state(self.gst.State.NULL)


class DesktopSession:
    def __init__(self, owner, peer, control, sound, tickets):
        self.owner, self.peer = owner, peer
        self.control, self.sound, self.tickets = control, sound, tickets
        self.stopped = Event()
        self.id = secrets.token_urlsafe(24)
        self.lock = RLock()
        self.deadline = lease_time() + LEASE
        self.monitor = 0
        self.quality = 1
        self.monitors = []
        self.events = deque()
        self.frame = self.audio = b""
        self.status = "pending"
        self.error = ""
        self.thread = Thread(target=self.run, daemon=True, name="niebla-remote")

    def authorize(self):
        with self.owner.link.lock:
            for cap, ticket in self.tickets.items():
                self.owner.link.require(self.peer, cap, ticket)
        if self.stopped.is_set():
            raise net.Rejected(403, "La sesión remota se cerró.")

    def poll(self, value):
        monitor, quality, events = validate_poll(value)
        self.authorize()
        with self.lock:
            if events and not self.control:
                raise net.Rejected(403, "Entrada remota no autorizada.")
            if self.monitors and monitor >= len(self.monitors):
                raise net.Rejected(400, "Monitor inválido.")
            if len(self.events) + len(events) > 256:
                self.stopped.set()
                raise net.Rejected(429, "Demasiados eventos pendientes.")
            self.deadline = lease_time() + LEASE
            if self.monitor != monitor:
                self.frame = b""
            self.monitor, self.quality = monitor, quality
            if self.status == "active":
                self.events.extend((monitor, event) for event in events)
            result = {"status": self.status, "error": self.error, "monitors": self.monitors,
                      "monitor": self.monitor, "frame": b64encode(self.frame).decode(),
                      "audio": b64encode(self.audio).decode(), "pendingInput": len(self.events)}
            self.frame = self.audio = b""
        self.authorize()
        return result

    def input(self, portal, session, node, size, event):
        kind, a, b = event
        options = (session, {})
        if kind == "absolute":
            portal.call(REMOTE, "NotifyPointerMotionAbsolute", "(oa{sv}udd)",
                        options + (node, float(a * max(0, size[0] - 1)), float(b * max(0, size[1] - 1))))
        elif kind == "key":
            portal.call(REMOTE, "NotifyKeyboardKeycode", "(oa{sv}iu)", options + (a, int(b)))
        elif kind == "keysym":
            portal.call(REMOTE, "NotifyKeyboardKeysym", "(oa{sv}iu)", options + (a, int(b)))
        elif kind == "button":
            portal.call(REMOTE, "NotifyPointerButton", "(oa{sv}iu)", options + (a, int(b)))
        elif kind == "scroll":
            portal.call(REMOTE, "NotifyPointerAxis", "(oa{sv}dd)", options + (float(a), float(b)))

    def run(self):
        portal = capture = sound = None
        try:
            self.authorize()
            portal = Portal(self.stopped)
            if not unlocked(portal):
                raise RuntimeError("Desbloquea el escritorio para iniciar Niebla Remote.")
            persist = UNATTENDED in self.tickets
            restore = self.owner.take_restore(self) if persist else None
            session, streams, token = portal.desktop(self.control, persist, restore)
            if persist and token:
                self.owner.save_restore(self, token)
            portal.watch(SESSION, "Closed", lambda *_: self.stopped.set(), path=session)
            self.authorize()
            if not unlocked(portal):
                raise RuntimeError("El escritorio se bloqueó.")
            nodes = []
            for node, properties in streams[:64]:
                width, height = properties.get("logical_size", properties.get("size", (0, 0)))
                if 0 < width <= 32768 and 0 < height <= 32768:
                    nodes.append((node, (width, height)))
            if not nodes:
                raise RuntimeError("El portal no proporcionó tamaños de monitor.")
            capture = Capture(portal, session)
            if self.sound:
                sound = Sound()
            with self.lock:
                self.monitors = [{"width": size[0], "height": size[1]} for _, size in nodes]
                self.status = "active"
            previous = None
            pressed = set()
            check = 0
            while not self.stopped.is_set():
                portal.pump()
                self.authorize()
                if lease_time() > self.deadline:
                    break
                if monotonic() >= check:
                    if not unlocked(portal):
                        raise RuntimeError("El escritorio se bloqueó.")
                    check = monotonic() + 0.5
                with self.lock:
                    monitor, quality = self.monitor, self.quality
                    events = tuple(self.events)
                    self.events.clear()
                if monitor >= len(nodes):
                    monitor = 0
                    with self.lock:
                        self.monitor = 0
                node, size = nodes[monitor]
                if previous is not None and previous[0] != monitor:
                    for kind, code in pressed:
                        self.authorize()
                        self.input(portal, session, node, size, (kind, code, False))
                    pressed.clear()
                if previous != (monitor, quality):
                    capture.configure(node, size, quality)
                    previous = (monitor, quality)
                for target, event in events:
                    self.authorize()
                    if target == monitor:
                        self.input(portal, session, node, size, event)
                        kind, code, down = event
                        if kind in ("key", "keysym", "button"):
                            if down:
                                pressed.add((kind, code))
                            else:
                                pressed.discard((kind, code))
                frame = capture.sample()
                pcm = sound.sample() if sound else b""
                with self.lock:
                    if frame and monitor == self.monitor:
                        self.frame = frame
                    if pcm:
                        self.audio = (self.audio + pcm)[-MAX_AUDIO:]
                self.stopped.wait(0.015)
        except (OSError, ValueError, RuntimeError, ImportError, GLib.Error, subprocess.SubprocessError) as error:
            with self.lock:
                self.error = str(error)
        finally:
            self.stopped.set()
            if sound:
                sound.close()
            if capture:
                capture.close()
            if portal:
                portal.close()
            with self.lock:
                self.frame = self.audio = b""
                self.events.clear()
                self.status = "closed"


class Remote:
    def __init__(self, link):
        self.link = link
        self.lock = RLock()
        self.session = None
        self.tokens_path = link.directory / "remote-restore.json"
        self.tokens = core.read_json(self.tokens_path, {})
        if not isinstance(self.tokens, dict):
            self.tokens = {}

    def take_restore(self, session):
        session.authorize()
        key = "control" if session.control else "view"
        with self.link.lock, self.lock:
            session.authorize()
            values = self.tokens.get(session.peer, {})
            token = values.pop(key, None)
            core.write_json(self.tokens_path, self.tokens)
            return token

    def save_restore(self, session, token):
        with self.link.lock, self.lock:
            session.authorize()
            key = "control" if session.control else "view"
            self.tokens.setdefault(session.peer, {})[key] = token
            core.write_json(self.tokens_path, self.tokens)

    def forget(self, peer):
        with self.lock:
            if self.tokens.pop(peer, None) is not None:
                core.write_json(self.tokens_path, self.tokens)

    def start(self, peer, value):
        if not isinstance(value, dict) or any(type(value.get(k)) is not bool for k in ("control", "audio")):
            raise net.Rejected(400, "Opciones de sesión inválidas.")
        caps = [SCREEN]
        if value["control"]:
            caps.append(INPUT)
        if value["audio"]:
            caps.append(AUDIO)
        with self.link.lock:
            if UNATTENDED in self.link.require(peer)["allowed"]:
                caps.append(UNATTENDED)
            tickets = {cap: self.link.ticket(peer, cap) for cap in caps if self.link.require(peer, cap)}
            with self.lock:
                if self.session and self.session.thread.is_alive():
                    raise net.Rejected(409, "Ya existe una sesión remota.")
                self.session = DesktopSession(self, peer, value["control"], value["audio"], tickets)
                self.session.thread.start()
        return {"status": "pending", "session": self.session.id}

    def stop(self, peer=None, cap=None):
        with self.lock:
            session = self.session
            if session and (peer is None or session.peer == peer) and (cap is None or cap in session.tickets):
                session.stopped.set()

    def tick(self, now):
        with self.lock:
            session = self.session
            if session and lease_time() > session.deadline:
                session.stopped.set()

    def view(self):
        with self.lock:
            session = self.session
            if session and session.thread.is_alive():
                return {"peer": session.peer, "status": session.status, "error": session.error}
        return {}

    def request(self, request, peer, method):
        if method != "POST":
            raise net.Rejected(404, "Operación desconocida.")
        with self.link.lock:
            self.link.require(peer, SCREEN)
        value = request.json_body(32768)
        if not isinstance(value, dict):
            raise net.Rejected(400, "Solicitud inválida.")
        if request.path == "/v1/remote/start":
            return self.start(peer, value)
        with self.lock:
            session = self.session
            if not session or session.peer != peer or value.get("session") != session.id:
                raise net.Rejected(404, "No hay una sesión remota para este equipo.")
        if request.path == "/v1/remote/stop":
            session.stopped.set()
            return {}
        if request.path == "/v1/remote/poll":
            if session.stopped.is_set():
                with session.lock:
                    return {"status": "closed", "error": session.error}
            return session.poll(value)
        raise net.Rejected(404, "Operación desconocida.")
