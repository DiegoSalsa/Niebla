# SPDX-License-Identifier: MIT
"""Lifecycle of authorized, authenticated desktop and audio channels."""
import socket
import subprocess
from threading import RLock, Thread
from time import monotonic

import niebla_link_audio as audio
import niebla_link_clipboard as clipboard
from niebla_link_input import Input
from niebla_link_layout import Layout, local_screens, screens
from niebla_link_live import Channel, connect
import niebla_link_transport as net

CAPS = ("input", "audio")
MAX_INPUT_PEERS = 7  # leave independent capacity for the other Link features


def configuration(value, capability):
    if not isinstance(value, dict) or any(type(value.get(key)) is not bool for key in ("enabled", "automatic")):
        raise ValueError("Opciones de escritorio compartido inválidas.")
    result = {"enabled": value["enabled"], "automatic": value["automatic"]}
    if capability == "audio":
        result.update(audio.options(value))
        if result["enabled"] and result["mode"] == "apps" and not result["applications"]:
            raise ValueError("Selecciona las aplicaciones cuyo audio deseas compartir.")
    return result


class Desktop:
    def __init__(self, link, directory):
        self.link = link
        self.directory = directory
        self.layout = Layout(directory, link.id)
        for forgotten in (self.layout.positions.keys() | self.layout.geometry.keys()) - link.peers.keys():
            self.layout.forget(forgotten)
        self.lock = RLock()
        self.enabled = {cap: set() for cap in CAPS}
        self.channels = {}
        self.connecting = set()
        self.due = {}
        self.errors = {}
        self.audio_options = {}
        self.audio_session = None
        self.audio_peer = None
        self.input = Input(self.layout, directory, lambda peer: self.authorize(peer, "input"),
                           clipboard_allowed=self.clipboard_allowed)
        self.closed = False
        self.initialized = False
        self.geometry_busy = False
        self.geometry_due = 0
        self.automatic_input = set()

    def clipboard_allowed(self, peer):
        with self.link.lock:
            try:
                self.link.require(peer, "input")
                self.link.require(peer, "clipboardSync")
            except net.Rejected:
                return False
        return clipboard.available()

    def authorize(self, peer, capability, ticket=None):
        with self.link.lock:
            saved = self.link.require(peer, capability, ticket)
        with self.lock:
            if self.closed or peer not in self.enabled[capability]:
                raise net.Rejected(403, "La capacidad de escritorio compartido está desactivada.")
        return saved

    def enable(self, peer, capability, options):
        with self.lock:
            if self.closed:
                return
            if capability == "audio" and options["enabled"] and self.enabled["audio"] - {peer}:
                raise ValueError("Desactiva el audio del otro equipo antes de iniciar otra sesión.")
            if capability == "input" and options["enabled"] and len(self.enabled["input"] - {peer}) >= MAX_INPUT_PEERS:
                raise ValueError("Hay demasiados equipos habilitados para periféricos simultáneos.")
            was_enabled = peer in self.enabled[capability]
            self.errors.pop((peer, capability), None)
            self.due.pop((peer, capability), None)
            if options["enabled"]:
                self.enabled[capability].add(peer)
            else:
                self.enabled[capability].discard(peer)
            if capability == "input":
                if options["automatic"]:
                    self.automatic_input.add(peer)
                else:
                    self.automatic_input.discard(peer)
                peers = set(self.enabled["input"])
                automatic = bool(peers & self.automatic_input)
            else:
                previous = self.audio_options.get(peer)
                self.audio_options[peer] = audio.options(options)
                changed = previous != self.audio_options[peer]
                session = self.audio_session if self.audio_peer == peer else None
            channel = self.channels.get((peer, capability))
        if not options["enabled"] or (capability == "audio" and was_enabled and changed):
            if channel:
                channel.close()
            if capability == "audio" and session:
                session.close()
        if capability == "input":
            if not options["enabled"]:
                self.input.disconnect(peer, channel)
            self.input.enable(peers, automatic, retry=options["enabled"])

    def revoke(self, peer, capability=None, forget=False):
        for cap in CAPS:
            if capability is not None and cap != capability:
                continue
            self.enable(peer, cap, {"enabled": False, "automatic": False, "mode": "apps", "applications": []})
        if forget:
            self.layout.forget(peer)

    def close(self):
        with self.lock:
            self.closed = True
            channels = tuple(self.channels.values())
            self.enabled = {cap: set() for cap in CAPS}
            session = self.audio_session
        self.input.enable(set(), bool(self.automatic_input))
        for channel in channels:
            channel.close()
        if session:
            session.close()
        # Wait only for the native cleanup paths, never for user interaction.
        deadline = monotonic() + 3
        native = self.input.native
        if native and native.thread.is_alive():
            native.thread.join(timeout=max(0, deadline - monotonic()))
        if session and session.thread.is_alive():
            session.thread.join(timeout=max(0, deadline - monotonic()))

    def refresh_geometry(self):
        try:
            geometry = local_screens()
            if not self.input.ready:
                self.layout.update(self.link.id, geometry)
        except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError):
            pass
        finally:
            with self.lock:
                self.geometry_busy = False

    def request_geometry(self):
        with self.lock:
            now = monotonic()
            if now < self.geometry_due or self.geometry_busy or self.input.ready:
                return
            self.geometry_busy = True
            self.geometry_due = now + 30
        Thread(target=self.refresh_geometry, daemon=True, name="link-geometry").start()

    def remember_geometry(self, peer, result):
        if not result.get("screens"):
            return
        try:
            geometry = screens(result["screens"])
            with self.input.lock:
                if self.layout.update(peer, geometry):
                    self.input.release()
                    self.input.refresh()
        except (ValueError, TypeError):
            pass

    def advertised_screens(self):
        self.request_geometry()
        with self.layout.lock:
            return [rect.as_dict() for rect in self.layout.geometry.get(self.link.id, ())]

    def move(self, peer, value):
        with self.link.lock:
            self.link.require(peer)
            peers = tuple(self.link.peers)
        with self.input.lock:
            self.input.release()
            self.layout.move(peer, value, peers)
            self.input.refresh()

    def restore_auto(self):
        with self.link.lock:
            configs = [(peer, cap, saved.get("desktop", {}).get(cap, {})) for peer, saved in self.link.peers.items()
                       for cap in CAPS if cap in saved["allowed"]]
        for peer, cap, options in configs:
            if options.get("automatic"):
                try:
                    self.enable(peer, cap, configuration(options | {"enabled": True}, cap))
                except (ValueError, OSError) as error:
                    with self.lock:
                        self.errors[peer, cap] = str(error)

    def available(self, peer, cap):
        if cap == "input":
            return self.input.ready
        with self.lock:
            return self.audio_session is None or (self.audio_peer == peer and not self.audio_session.thread.is_alive())

    def tick(self, now):
        with self.lock:
            if self.closed:
                return
            initialize = not self.initialized
            self.initialized = True
            needs_geometry = initialize or bool(self.enabled["input"])
        if needs_geometry:
            self.request_geometry()
        if initialize:
            self.restore_auto()
        with self.lock:
            peers = set(self.enabled["input"])
            automatic = bool(peers & self.automatic_input)
            candidates = [(peer, cap) for cap in CAPS for peer in self.enabled[cap]]
        if peers:
            self.input.enable(peers, automatic)
        for peer, cap in candidates:
            with self.link.lock:
                if not self.link.endpoints(peer):
                    continue
            if self.link.id > peer or not self.available(peer, cap):
                continue
            key = peer, cap
            with self.lock:
                if (key in self.channels or key in self.connecting or key in self.errors
                        or now < self.due.get(key, 0) or peer not in self.enabled[cap]):
                    continue
                self.connecting.add(key)
                self.due[key] = now + 4
            Thread(target=self.connect, args=(peer, cap), daemon=True, name=f"link-live-{cap}").start()

    def connect(self, peer, cap):
        try:
            with self.link.lock:
                ticket = self.link.ticket(peer, cap)
                saved = self.link.require(peer, cap, ticket)
                endpoints = self.link.endpoints(peer)
            self.authorize(peer, cap, ticket)
            for address, port, _ in endpoints:
                try:
                    with connect(address, port + 1, saved["certificate"], self.link.pem, peer, cap) as (connection, initial):
                        self.run_channel(peer, cap, ticket, connection, initial)
                    return
                except (OSError, ValueError, RuntimeError):
                    continue
        except (OSError, ValueError, RuntimeError):
            pass
        finally:
            with self.lock:
                self.connecting.discard((peer, cap))

    def accept(self, request, peer, cap):
        if self.link.id < peer or not self.available(peer, cap):
            raise net.Rejected(409, "El escritorio compartido local todavía no está preparado.")
        with self.link.lock:
            ticket = self.link.ticket(peer, cap)
        self.authorize(peer, cap, ticket)
        request.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def accepted():
            request.send_response_only(200)
            request.send_header("Content-Type", "application/x-niebla-live")
            request.end_headers()
            request.wfile.flush()

        self.run_channel(peer, cap, ticket, request.connection, b"", accepted)

    def run_channel(self, peer, cap, ticket, connection, initial, accepted=None):
        self.authorize(peer, cap, ticket)
        key = peer, cap
        session = None
        with self.lock:
            if peer not in self.enabled[cap] or key in self.channels or not self.available(peer, cap):
                raise net.Rejected(409, "Ya existe una conexión de esta capacidad.")
            if cap == "input":
                receive = lambda kind, data: self.input.receive(peer, kind, data)
            else:
                def receive(kind, data):
                    session.receive(kind, data)
            channel = Channel(connection, cap, lambda: self.authorize(peer, cap, ticket), receive, initial)
            self.channels[key] = channel
            if cap == "audio":
                session = audio.AudioSession(self.directory, channel, self.audio_options[peer], self.audio_completed)
                self.audio_session, self.audio_peer = session, peer
        try:
            if accepted:
                accepted()
            if cap == "input":
                self.input.connect(peer, channel)
            else:
                session.start()
            channel.run()
        except (ValueError, OSError, RuntimeError):
            channel.close()
        finally:
            channel.dispose()
            with self.lock:
                if self.channels.get(key) is channel:
                    self.channels.pop(key, None)
            if cap == "input":
                self.input.disconnect(peer, channel)
            elif session:
                session.close()

    def audio_completed(self, session, message):
        with self.lock:
            if self.audio_session is session:
                peer = self.audio_peer
                self.audio_session, self.audio_peer = None, None
                if message and peer in self.enabled["audio"]:
                    self.errors[peer, "audio"] = message

    def view(self, peers):
        with self.lock:
            enabled = {cap: set(values) for cap, values in self.enabled.items()}
            connected = set(self.channels)
            errors = dict(self.errors)
            streaming = self.audio_peer if self.audio_session and self.audio_session.streaming else None
        with self.input.lock:
            state = {"inputReady": self.input.ready, "inputArmed": self.input.armed,
                     "inputTarget": self.input.outgoing or "", "inputSource": self.input.incoming or "",
                     "audioPeer": streaming or "", "layout": self.layout.view(peers),
                     "clipboardAvailable": clipboard.available()}
            input_error = self.input.error
        return state, {peer: {"inputEnabled": peer in enabled["input"], "audioEnabled": peer in enabled["audio"],
                              "inputConnected": (peer, "input") in connected, "audioConnected": (peer, "audio") in connected,
                              "inputError": errors.get((peer, "input"), input_error if peer in enabled["input"] else ""),
                              "audioError": errors.get((peer, "audio"), "")}
                       for peer in peers}
