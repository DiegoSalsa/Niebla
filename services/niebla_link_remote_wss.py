# SPDX-License-Identifier: MIT
"""HTTPS rendezvous and WebSocket transport for the inner Link TLS session."""
import http.client
import json
import re
import socket
from threading import Event, Thread
from time import monotonic

from gi.repository import Gio, GLib

import niebla_link_transport as net

SESSION = re.compile(r"[0-9a-f]{32}")
PATH = "/api/relay"
MAX_BUFFER = 4 * 1024 * 1024


class TunnelRequest(net.Request):
    # A WebSocket is reused across polls; the LAN protocol remains HTTP/1.0.
    protocol_version = "HTTP/1.1"

    def respond(self, code, value):
        if code >= 400:
            self.close_connection = True
        super().respond(code, value)


def pending(options):
    connection = http.client.HTTPSConnection(options["relayHost"], options["relayPort"], timeout=6)
    try:
        connection.request("GET", PATH, headers={"Authorization": "Bearer " + options["channel"]})
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"Retransmisor HTTP {response.status}.")
            data = json.loads(response.read(2048))
        selected = data.get("session")
        return selected if isinstance(selected, str) and SESSION.fullmatch(selected) else None
    finally:
        connection.close()


def serve_tls(network, local, stopped):
    secured = None
    try:
        local.settimeout(12)
        secured = network.link.server_tls.wrap_socket(local, server_side=True)
        network.track(secured, stopped)
        # Each request revalidates the peer's independent permission.
        TunnelRequest(secured, ("relay", 0), network)
    except (OSError, ValueError):
        pass
    finally:
        if secured is not None:
            network.release(secured)
        network.release(local)


def tunnel(network, stopped, options, selected):
    import gi
    gi.require_version("Soup", "3.0")
    from gi.repository import Soup

    context = GLib.MainContext.new()
    context.push_thread_default()
    connection = local = wire = worker = None
    cancelled = Gio.Cancellable()
    closed = Event()
    ready = Event()
    incoming = bytearray()
    errors = []

    def message(_connection, kind, data):
        payload = data.get_data()
        if kind == Soup.WebsocketDataType.TEXT:
            if payload == b"OK" and not ready.is_set():
                ready.set()
            else:
                closed.set()
        elif ready.is_set() and len(incoming) + len(payload) <= MAX_BUFFER:
            incoming.extend(payload)
        else:
            closed.set()

    def connected(session, result, *_):
        nonlocal connection
        try:
            connection = session.websocket_connect_finish(result)
            connection.set_max_incoming_payload_size(65536)
            connection.set_keepalive_interval(20)
            connection.connect("message", message)
            connection.connect("closed", lambda *_: closed.set())
            connection.connect("error", lambda *_: closed.set())
        except GLib.Error as error:
            errors.append(str(error))
            closed.set()

    try:
        session = Soup.Session()
        session.set_timeout(8)
        authority = f"{options['relayHost']}:{options['relayPort']}"
        request = Soup.Message.new("GET", f"wss://{authority}{PATH}")
        headers = request.get_request_headers()
        headers.append("Authorization", "Bearer " + options["channel"])
        headers.append("X-Niebla-Session", selected)
        headers.append("X-Niebla-Role", "listen")
        session.websocket_connect_async(request, None, None, GLib.PRIORITY_DEFAULT, cancelled, connected)
        deadline = monotonic() + 22
        while not (closed.is_set() or stopped.is_set() or ready.is_set() or monotonic() > deadline):
            while context.pending():
                context.iteration(False)
            stopped.wait(0.01)
        if not ready.is_set():
            if not stopped.is_set():
                raise OSError(errors[0] if errors else "El otro equipo no completó la conexión WebSocket.")
            return
        local, wire = socket.socketpair()
        network.track(local, stopped)
        network.track(wire, stopped)
        worker = Thread(target=serve_tls, args=(network, local, stopped), daemon=True, name="niebla-wss-tls")
        worker.start()
        wire.setblocking(False)
        while not (closed.is_set() or stopped.is_set()):
            while context.pending():
                context.iteration(False)
            if incoming:
                try:
                    sent = wire.send(incoming)
                    del incoming[:sent]
                except BlockingIOError:
                    pass
            try:
                data = wire.recv(65536)
                if not data:
                    break
                connection.send_binary(data)
            except BlockingIOError:
                stopped.wait(0.004)
    finally:
        cancelled.cancel()
        if connection is not None and connection.get_state() == Soup.WebsocketState.OPEN:
            connection.close(1000, "Tunnel closed")
            deadline = monotonic() + 0.2
            while context.pending() and monotonic() < deadline:
                context.iteration(False)
        for endpoint in (wire, local):
            if endpoint is not None:
                network.release(endpoint)
        if worker is not None:
            worker.join(1)
        context.pop_thread_default()
