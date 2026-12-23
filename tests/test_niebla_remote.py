# SPDX-License-Identifier: MIT
from ipaddress import IPv4Interface
import json
from pathlib import Path
import socket
import sys
import tempfile
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

import niebla_link as link
import niebla_link_remote as remote
from niebla_link_remote_network import RemoteListener
import niebla_link_transport as net
from niebla_remote_relay import RelayServer, bridge, line


def ports():
    while True:
        with socket.socket() as first, socket.socket() as second:
            first.bind(("127.0.0.1", 0))
            port = first.getsockname()[1]
            try:
                second.bind(("127.0.0.1", port + 1))
                return port
            except (OSError, OverflowError):
                continue


def cert(path):
    return path.read_text().partition(net.PEM_END)[0] + net.PEM_END + "\n"


class RemoteTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.host = link.Link(self.directory / "host", lambda: {}, address="127.0.0.1",
                              port=ports(), interfaces=[IPv4Interface("127.0.0.1/8")])
        self.host.start()
        self.addCleanup(self.host.stop)
        self.phone = self.directory / "phone.pem"
        self.peer = net.identity(self.phone)

    def pair(self):
        self.host.local("remotePair", self.peer, json.dumps({"name": "Teléfono", "certificate": cert(self.phone)}))

    def request(self, path, value=None):
        with net.peer_connection("127.0.0.1", self.host.port + 1, self.phone, cert(self.host.pem),
                                 self.host.id, monotonic() + 5) as connection:
            connection.request("POST", "/v1/remote/" + path, json.dumps(value or {}))
            with connection.getresponse() as response:
                return response.status, json.loads(response.read())

    def test_pair_code_and_independent_permissions(self):
        with self.assertRaises(ValueError):
            self.host.local("remotePair", "A" * 52, json.dumps({"name": "Teléfono", "certificate": cert(self.phone)}))
        self.pair()
        self.assertEqual(self.host.peers[self.peer]["allowed"], [])
        self.assertEqual(self.request("start", {"control": False, "audio": False})[0], 403)
        self.host.local("allow", self.peer, remote.SCREEN)
        self.assertEqual(self.request("start", {"control": True, "audio": False})[0], 403)
        self.assertEqual(self.request("start", {"control": False, "audio": True})[0], 403)
        self.assertEqual(self.request("codex/list")[0], 403)

    def test_session_id_and_immediate_revocation(self):
        self.pair()
        self.host.local("allow", self.peer, remote.SCREEN)
        entered = Event()

        def wait(session):
            entered.set()
            session.stopped.wait(5)

        with patch.object(remote.DesktopSession, "run", wait):
            status, result = self.request("start", {"control": False, "audio": False})
            self.assertEqual(status, 200)
            self.assertTrue(entered.wait(1))
            session = self.host.remote_desktop.session
            self.assertEqual(self.request("poll", {"session": "old"})[0], 404)
            self.assertEqual(self.request("poll", {"session": result["session"], "events": [["key", 28, True]]})[0], 403)
            self.assertEqual(self.request("poll", {"session": result["session"]})[0], 200)
            self.host.local("revoke", self.peer, remote.SCREEN)
            self.assertTrue(session.stopped.wait(1))
            self.assertEqual(self.request("poll", {"session": result["session"]})[0], 403)
            session.thread.join(1)

    def test_poll_reports_queued_input_for_flow_control(self):
        self.pair()
        self.host.local("allow", self.peer, remote.SCREEN)
        self.host.local("allow", self.peer, remote.INPUT)
        entered = Event()

        def wait(session):
            session.status = "active"
            entered.set()
            session.stopped.wait(5)

        with patch.object(remote.DesktopSession, "run", wait):
            status, result = self.request("start", {"control": True, "audio": False})
            self.assertEqual(status, 200)
            self.assertTrue(entered.wait(1))
            session = self.host.remote_desktop.session
            events = [["keysym", 65, True], ["keysym", 65, False]] * 12
            data = {"session": result["session"], "events": events}
            status, result = self.request("poll", data)
            self.assertEqual(status, 200)
            self.assertEqual(result["pendingInput"], 24)
            status, result = self.request("poll", data)
            self.assertEqual(result["pendingInput"], 48)
            with session.lock:
                session.events.clear()
            status, result = self.request("poll", {"session": data["session"]})
            self.assertEqual(result["pendingInput"], 0)
            self.host.remote_desktop.stop(self.peer)
            session.thread.join(1)

    def test_direct_internet_listener_limits_paths(self):
        self.pair()
        server = RemoteListener("127.0.0.1", 0, self.host)
        server.remote_only = True
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with net.peer_connection("127.0.0.1", server.server_address[1], self.phone, cert(self.host.pem),
                                 self.host.id, monotonic() + 3) as connection:
            connection.request("GET", "/v1/status")
            with connection.getresponse() as response:
                self.assertEqual(response.status, 404)

    def test_persisted_token_revoked_with_permission(self):
        self.pair()
        self.host.local("allow", self.peer, remote.SCREEN)
        self.host.local("allow", self.peer, remote.UNATTENDED)
        self.host.remote_desktop.tokens[self.peer] = {"view": "opaque"}
        self.host.local("revoke", self.peer, remote.UNATTENDED)
        self.assertNotIn(self.peer, self.host.remote_desktop.tokens)
        self.assertEqual(json.loads(self.host.remote_desktop.tokens_path.read_text()), {})

    def test_poll_validation(self):
        self.assertEqual(remote.validate_poll({"monitor": 1, "quality": 2, "events": [["absolute", 0.5, 1]]})[:2], (1, 2))
        for value in ({"monitor": True}, {"quality": 8}, {"events": [["absolute", -1, 1]]},
                      {"events": [["keysym", "A", True]]}, {"events": "foo"}):
            with self.assertRaises(ValueError):
                remote.validate_poll(value)


class RelayTest(unittest.TestCase):
    def test_opaque_tls_tunnel_with_mutual_link_authentication(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            relay_cert, host_cert, phone_cert = [directory / (name + ".pem") for name in ("relay", "host", "phone")]
            for path in (relay_cert, host_cert, phone_cert):
                net.identity(path)
            context = net.tls(relay_cert, server=True)
            relay = RelayServer(("127.0.0.1", 0), context)
            Thread(target=relay.serve_forever, daemon=True).start()
            self.addCleanup(relay.server_close)
            self.addCleanup(relay.shutdown)
            outer_context = net.tls(certificates=[cert(relay_cert)])
            channel = "a" * 64
            address = ("127.0.0.1", relay.server_address[1])
            host_context = net.tls(host_cert, server=True, certificates=[cert(phone_cert)])
            phone_context = net.tls(phone_cert, certificates=[cert(host_cert)])
            ready = Event()
            errors = []

            def host():
                try:
                    with outer_context.wrap_socket(socket.create_connection(address), server_hostname="relay") as outer:
                        outer.sendall(f"listen {channel}\n".encode())
                        ready.set()
                        self.assertEqual(line(outer), "OK")
                        local, tunnel = socket.socketpair()
                        pump = Thread(target=bridge, args=(outer, tunnel), daemon=True)
                        pump.start()
                        with host_context.wrap_socket(local, server_side=True) as inner:
                            self.assertEqual(net.device_id(inner.getpeercert(binary_form=True)), net.identity(phone_cert))
                            self.assertEqual(inner.recv(64), b"opaque request")
                            inner.sendall(b"opaque response")
                        pump.join(2)
                except BaseException as error:
                    errors.append(error)

            worker = Thread(target=host, daemon=True)
            worker.start()
            self.assertTrue(ready.wait(2))
            # Wait until the listener is registered by the relay server.
            deadline = monotonic() + 2
            while channel not in relay.waiting and monotonic() < deadline:
                Event().wait(0.01)
            with outer_context.wrap_socket(socket.create_connection(address), server_hostname="relay") as outer:
                outer.settimeout(5)
                outer.sendall(f"connect {channel}\n".encode())
                self.assertEqual(line(outer), "OK")
                local, tunnel = socket.socketpair()
                Thread(target=bridge, args=(outer, tunnel), daemon=True).start()
                with phone_context.wrap_socket(local, server_hostname="host") as inner:
                    inner.settimeout(5)
                    self.assertEqual(net.device_id(inner.getpeercert(binary_form=True)), net.identity(host_cert))
                    inner.sendall(b"opaque request")
                    self.assertEqual(inner.recv(64), b"opaque response")
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
