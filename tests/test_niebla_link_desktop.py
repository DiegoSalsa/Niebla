# SPDX-License-Identifier: MIT
from ipaddress import IPv4Interface
from pathlib import Path
import socket
import sys
import tempfile
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

import niebla_link as link
from niebla_link_input import Input, validate_events
from niebla_link_layout import Layout, Rect, screens
import niebla_link_live as live
import niebla_link_transport as net
from test_niebla_link import available_ports

OWN, RIGHT, FAR = "A" * 52, "B" * 52, "C" * 52


class GeometryTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.layout = Layout(self.root, OWN)
        self.layout.update(OWN, (Rect(0, 0, 1920, 1080), Rect(0, -900, 1600, 900)))
        self.layout.update(RIGHT, (Rect(0, 0, 1280, 720),))
        self.layout.move(RIGHT, {"x": 1920, "y": 1050}, [RIGHT])

    def test_screen_placement_round_trips_and_respects_overlap(self):
        self.assertEqual(self.layout.barriers([RIGHT])[1][2], (1920, 150, 1920, 869))
        entered, point = self.layout.enter(self.layout.barriers([RIGHT])[1], (1921, 400))
        self.assertEqual(entered, RIGHT)
        self.assertEqual(self.layout.native(RIGHT, point), (1, 250))
        self.assertEqual(self.layout.advance(RIGHT, point, -20, 0, [RIGHT])[0], OWN)
        reopened = Layout(self.root, OWN)
        reopened.update(OWN, self.layout.geometry[OWN])
        self.assertEqual(reopened.view([RIGHT]), self.layout.view([RIGHT]))

    def test_multi_peer_crossing_and_display_resolution_changes(self):
        self.layout.update(FAR, (Rect(0, 0, 800, 600),))
        self.layout.move(FAR, {"x": 3200, "y": 1100}, [RIGHT, FAR])
        self.assertEqual(self.layout.advance(RIGHT, (3190, 1300), 20, 0, [RIGHT, FAR])[0], FAR)
        self.assertFalse(self.layout.barriers([FAR]), "El equipo lejano se movió al desconectar su vecino")
        self.layout.update(RIGHT, (Rect(0, 0, 1600, 900),))
        self.assertEqual(self.layout.arrange([RIGHT])[RIGHT].width, 1600)
        with self.assertRaises(ValueError):
            screens([{"x": 0, "y": 0, "width": -2, "height": 3}])


class StubChannel:
    def __init__(self):
        self.messages = []

    def send(self, value):
        self.messages.append(value)
        return True


class InputTest(unittest.TestCase):
    def test_pointer_and_keyboard_routing_and_emergency_release(self):
        with tempfile.TemporaryDirectory() as directory:
            layout = Layout(Path(directory), OWN)
            for ident in (OWN, RIGHT, FAR):
                layout.update(ident, (Rect(0, 0, 100, 100),))
            layout.move(RIGHT, {"x": 100, "y": 0}, [RIGHT])
            layout.move(FAR, {"x": 200, "y": 0}, [RIGHT, FAR])
            ui = Input(layout, Path(directory), lambda _peer: None, Mock())
            ui.native, ui.ready = Mock(), True
            ui.peers = {RIGHT, FAR}
            right, far = StubChannel(), StubChannel()
            for peer, channel in ((RIGHT, right), (FAR, far)):
                ui.connect(peer, channel)
                ui.receive(peer, live.CONTROL, {"kind": "hello", "screens": [Rect(0, 0, 100, 100).as_dict()]})
            ui.activated(12, ui.barriers()[1], (100.0, 40.0))
            self.assertEqual(right.messages[-1], {"kind": "enter", "position": [0.0, 40.0]})
            events = [["motion", 10.0, 3.0], ["button", 272, True], ["discrete", 0, 120], ["key", 29, True]]
            ui.captured(11, events)
            self.assertEqual(right.messages[-1]["kind"], "enter")
            ui.captured(12, events)
            self.assertEqual(right.messages[-1]["events"],
                             [["absolute", 10.0, 43.0], ["button", 272, True], ["discrete", 0, 120], ["key", 29, True]])
            ui.captured(12, [["key", 56, True], ["key", 42, True], ["key", 57, True]])
            self.assertEqual(right.messages[-1], {"kind": "leave"})
            self.assertEqual(far.messages[-1]["kind"], "enter")
            ui.captured(12, [["key", 1, True]])
            self.assertIsNone(ui.outgoing)
            self.assertEqual(far.messages[-1], {"kind": "leave"})
            self.assertEqual(ui.native.post.call_args.args[:2], ("release", 12))

    def test_invalid_events_and_local_recovery_cancel_remote_injection(self):
        for event in (["key", True, True], ["absolute", float("inf"), 0], ["button", 10000, True]):
            with self.assertRaises(ValueError):
                validate_events([event])
        with tempfile.TemporaryDirectory() as directory:
            layout = Layout(Path(directory), OWN)
            layout.update(OWN, (Rect(0, 0, 100, 100),))
            ui = Input(layout, Path(directory), lambda _peer: None, Mock())
            channel = StubChannel()
            ui.native, ui.ready, ui.peers = Mock(), True, {RIGHT}
            ui.connect(RIGHT, channel)
            ui.receive(RIGHT, live.CONTROL, {"kind": "hello", "screens": [Rect(0, 0, 100, 100).as_dict()]})
            ui.receive(RIGHT, live.CONTROL, {"kind": "enter", "position": [10, 20]})
            previous = ui.generation
            self.assertTrue(ui.injection_allowed(RIGHT, previous))
            ui.recover_local()
            self.assertFalse(ui.injection_allowed(RIGHT, previous))
            self.assertEqual(ui.native.post.call_args.args, ("end", RIGHT, previous))
            self.assertEqual(channel.messages[-1], {"kind": "deny"})


class TransportTest(unittest.TestCase):
    def test_framing_is_bounded_and_a_silent_peer_times_out(self):
        decoder = live.Decoder()
        packet = live.encode(live.CONTROL, b'{"kind":"hello"}')
        self.assertEqual(list(decoder.feed(packet[:4])), [])
        self.assertEqual(list(decoder.feed(packet[4:])), [(live.CONTROL, b'{"kind":"hello"}')])
        with self.assertRaises(ValueError):
            list(decoder.feed(live.HEADER.pack(live.CONTROL, live.MAX_CONTROL + 1)))
        a, b = socket.socketpair()
        with a, b, patch.object(live, "LEASE", 0.08), patch.object(live, "HEARTBEAT", 0.02):
            channel = live.Channel(a, "input", lambda: None, Mock())
            began = monotonic()
            with self.assertRaises(TimeoutError):
                channel.run()
            self.assertLess(monotonic() - began, 0.5)
            self.assertTrue(channel.closed.is_set())

    def test_live_input_requires_pairing_permission_and_releases_on_revocation(self):
        with tempfile.TemporaryDirectory() as directory:
            port = available_ports()
            nodes = [link.Link(Path(directory) / str(index), lambda: {}, address=address, port=port,
                               interfaces=[IPv4Interface(address + "/8")])
                     for index, address in enumerate(("127.0.0.2", "127.0.0.3"))]
            a, b = sorted(nodes, key=lambda node: node.id)
            try:
                for source, target in ((a, b), (b, a)):
                    source.start()
                    source.discovery_event(target.id, "lan", (target.address, port, "peer"))
                a.pair(b.id, b.id)
                b.pair(a.id, a.id)

                def raw_channel():
                    return live.connect(b.address, port + 1, a.peers[b.id]["certificate"], a.pem, b.id, "input")

                b.desktop.input.ready = True
                with self.assertRaises(net.Rejected):
                    with raw_channel():
                        self.fail("unauthorized channel accepted")
                for source, target in ((a, b), (b, a)):
                    source.local("allow", target.id, "input")
                    source.desktop.enabled["input"].add(target.id)
                    source.desktop.input.peers.add(target.id)
                    source.desktop.input.ready = True
                    source.desktop.input.native = Mock()
                    source.desktop.layout.update(source.id, (Rect(0, 0, 100, 100),))
                with raw_channel() as (connection, initial):
                    received = Event()
                    client = live.Channel(connection, "input", lambda: None, lambda *_args: received.set(), initial)
                    worker = Thread(target=client.run)
                    worker.start()
                    try:
                        self.assertTrue(received.wait(2))
                        client.send({"kind": "hello", "screens": [Rect(0, 0, 100, 100).as_dict()]})
                        client.send({"kind": "enter", "position": [20, 30]})
                        deadline = monotonic() + 2
                        while b.desktop.input.incoming is None and monotonic() < deadline:
                            Event().wait(0.01)
                        self.assertEqual(b.desktop.input.incoming, a.id)
                        # The persistent input connection does not consume ordinary Link capacity.
                        self.assertIsInstance(a.request(b.id, "GET", "/v1/status"), dict)
                        b.local("revoke", a.id, "input")
                        self.assertTrue(client.closed.wait(2))
                        self.assertIsNone(b.desktop.input.incoming)
                        self.assertIn("end", [call.args[0] for call in b.desktop.input.native.post.call_args_list])
                    finally:
                        client.close()
                        worker.join(2)
            finally:
                for node in nodes:
                    native = node.desktop.input.native
                    if isinstance(native, Mock):
                        native.thread.is_alive.return_value = False
                    node.stop()


if __name__ == "__main__":
    unittest.main()
