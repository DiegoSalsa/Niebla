# SPDX-License-Identifier: MIT
"""Optional Internet direct listener and reverse TLS tunnel for Niebla Remote."""
import socket
import ssl
from threading import BoundedSemaphore, Event, RLock, Thread

from niebla_link_remote_wss import pending, tunnel

import niebla_core as core
import niebla_link_transport as net
from niebla_remote_relay import CHANNEL, bridge, close, line

REMOTE_PREFIX = "/v1/remote/"


class RemoteListener(net.Server):
    def verify_request(self, request, client_address):
        return True


class RemoteNetwork:
    def __init__(self, link, directory):
        self.link = link
        self.path = directory / "remote-network.json"
        self.options = core.read_json(self.path, {})
        if not isinstance(self.options, dict):
            self.options = {}
        self.lock = RLock()
        self.stopped = Event()
        self.stopped.set()
        self.listener = None
        self.sockets = set()
        self.direct = False
        self.relay_ready = 0
        self.error = ""
        self.started = False
        self.remote_only = True
        self.normal_slots = BoundedSemaphore(4)
        self.live_slots = BoundedSemaphore(1)

    def configure(self, value):
        if not isinstance(value, dict) or type(value.get("direct")) is not bool:
            raise ValueError("Opciones de red inválidas.")
        port = value.get("port", 42773)
        relay_port = value.get("relayPort", 4433)
        host = value.get("relayHost", "")
        channel = value.get("channel", "")
        mode = value.get("relayMode", "tcp")
        if (type(port) is not int or not 1024 <= port <= 65535 or
                type(relay_port) is not int or not 1 <= relay_port <= 65535 or
                not isinstance(host, str) or len(host) > 253 or any(c.isspace() or c in "/@?#" for c in host) or
                not isinstance(channel, str) or (host and not CHANNEL.fullmatch(channel)) or mode not in ("tcp", "wss")):
            raise ValueError("Puerto, servidor o canal de retransmisión inválido.")
        options = {"direct": value["direct"], "port": port, "relayPort": relay_port,
                   "relayHost": host, "channel": channel if host else "", "relayMode": mode}
        core.write_json(self.path, options)
        self.stop()
        self.options = options
        self.start()

    def start(self):
        with self.lock:
            if self.started or self.link.closed.is_set():
                return
            self.started = True
            self.stopped = stopped = Event()
            options = self.options
            self.error = ""
            if options.get("direct"):
                try:
                    self.listener = RemoteListener("0.0.0.0", options["port"], self.link)
                    self.listener.remote_only = True
                    Thread(target=self.listener.serve_forever, daemon=True, kwargs={"poll_interval": 0.2}).start()
                    self.direct = True
                except OSError as error:
                    self.error = str(error)
            if options.get("relayHost"):
                if options.get("relayMode") == "wss":
                    Thread(target=self.websocket_relay, args=(stopped, options), daemon=True, name="niebla-wss").start()
                else:
                    for _ in range(3):
                        Thread(target=self.relay, args=(stopped, options), daemon=True, name="niebla-relay").start()

    def stop(self):
        with self.lock:
            self.stopped.set()
            listener, self.listener = self.listener, None
            sockets = tuple(self.sockets)
            self.started = self.direct = False
        for connection in sockets:
            close(connection)
        if listener is not None:
            listener.shutdown()
            listener.server_close()

    def track(self, connection, stopped):
        with self.lock:
            if stopped.is_set():
                close(connection)
                raise OSError("Retransmisión cerrada.")
            self.sockets.add(connection)

    def release(self, connection):
        with self.lock:
            self.sockets.discard(connection)
        close(connection)

    def relay(self, stopped, options):
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        while not stopped.is_set():
            outer = left = right = secured = worker = None
            try:
                raw = socket.create_connection((options["relayHost"], options["relayPort"]), timeout=5)
                try:
                    outer = context.wrap_socket(raw, server_hostname=options["relayHost"])
                except BaseException:
                    raw.close()
                    raise
                self.track(outer, stopped)
                with self.lock:
                    self.error = ""
                outer.sendall(f"listen {options['channel']}\n".encode())
                outer.settimeout(50)
                with self.lock:
                    self.relay_ready += 1
                try:
                    if line(outer) != "OK":
                        raise OSError("Canal no disponible.")
                finally:
                    with self.lock:
                        self.relay_ready -= 1
                left, right = socket.socketpair()
                self.track(left, stopped)
                self.track(right, stopped)
                worker = Thread(target=bridge, args=(outer, right), daemon=True)
                worker.start()
                left.settimeout(6)
                secured = self.link.server_tls.wrap_socket(left, server_side=True)
                self.track(secured, stopped)
                net.Request(secured, ("relay", 0), self)
                self.release(secured)
                secured = None
                worker.join(timeout=2)
            except (OSError, ValueError) as error:
                if not stopped.is_set():
                    with self.lock:
                        self.error = str(error)
            finally:
                for connection in (secured, left, right, outer):
                    if connection:
                        self.release(connection)
            stopped.wait(0.2)

    def websocket_relay(self, stopped, options):
        seen = None
        ready = False
        workers = []
        try:
            while not stopped.is_set():
                try:
                    selected = pending(options)
                    with self.lock:
                        self.error = ""
                        if not ready:
                            self.relay_ready += 1
                            ready = True
                    workers = [worker for worker in workers if worker.is_alive()]
                    if selected and selected != seen and len(workers) < 2:
                        seen = selected
                        worker = Thread(target=self.websocket_tunnel, args=(stopped, options, selected),
                                        daemon=True, name="niebla-wss-tunnel")
                        workers.append(worker)
                        worker.start()
                except (OSError, ValueError) as error:
                    with self.lock:
                        if ready:
                            self.relay_ready -= 1
                            ready = False
                        if not stopped.is_set():
                            self.error = str(error)
                stopped.wait(3)
        finally:
            with self.lock:
                if ready:
                    self.relay_ready -= 1

    def websocket_tunnel(self, stopped, options, selected):
        try:
            tunnel(self, stopped, options, selected)
        except (OSError, ValueError, ImportError) as error:
            if not stopped.is_set():
                with self.lock:
                    self.error = str(error)

    def view(self):
        with self.lock:
            return {"options": self.options, "direct": self.direct, "relay": self.relay_ready > 0, "error": self.error}
