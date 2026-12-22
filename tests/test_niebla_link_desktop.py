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
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

import niebla_link as link
import niebla_link_audio as audio
import niebla_link_clipboard as clipboard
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
    def test_automatic_input_recovers_after_native_session_loss(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = Mock(side_effect=lambda _owner, _dir, persistent: Mock(persistent=persistent))
            ui = Input(Layout(Path(directory), OWN), Path(directory), lambda _peer: None, backend)
            ui.enable({RIGHT}, automatic=True)
            original = ui.native
            ui.native_ready()
            original.thread.is_alive.return_value = False
            with patch("niebla_link_input.monotonic", return_value=100):
                ui.native_closed(original, "device lost", retryable=True)
                ui.enable({RIGHT}, automatic=True)
            self.assertFalse(ui.ready)
            self.assertEqual(backend.call_count, 1)
            with patch("niebla_link_input.monotonic", return_value=104):
                ui.enable({RIGHT}, automatic=True)
                self.assertEqual(backend.call_count, 2)
                ui.native_ready()
                self.assertTrue(ui.ready)
                self.assertFalse(ui.error)
                ui.native.thread.is_alive.return_value = False
                ui.native_closed(ui.native, "consent denied", retryable=False)
            with patch("niebla_link_input.monotonic", return_value=200):
                ui.enable({RIGHT}, automatic=True)
                self.assertEqual(backend.call_count, 2)
                ui.enable({RIGHT}, automatic=True, retry=True)
                self.assertEqual(backend.call_count, 3)

    def test_enabling_automatic_input_recreates_the_session_with_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = Mock(side_effect=lambda _owner, _dir, persistent: Mock(persistent=persistent))
            ui = Input(Layout(Path(directory), OWN), Path(directory), lambda _peer: None, backend)
            ui.enable({RIGHT})
            original = ui.native
            ui.enable({RIGHT}, automatic=True, retry=True)
            original.stop.assert_called_once()
            original.thread.is_alive.return_value = False
            ui.native_closed(original, "", retryable=False)
            ui.enable({RIGHT}, automatic=True)
            self.assertTrue(ui.native.persistent)
            self.assertEqual(backend.call_count, 2)

    def test_pointer_and_keyboard_routing_and_emergency_release(self):
        with tempfile.TemporaryDirectory() as directory:
            layout = Layout(Path(directory), OWN)
            for ident in (OWN, RIGHT, FAR):
                layout.update(ident, (Rect(0, 0, 100, 100),))
            layout.move(RIGHT, {"x": 100, "y": 0}, [RIGHT])
            layout.move(FAR, {"x": 200, "y": 0}, [RIGHT, FAR])
            ui = Input(layout, Path(directory), lambda _peer: None)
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
            ui = Input(layout, Path(directory), lambda _peer: None)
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

    def test_clipboard_follows_control_and_returns_changed_text(self):
        with tempfile.TemporaryDirectory() as directory:
            nodes = []
            permissions = {OWN, RIGHT}
            for own, peer in ((OWN, RIGHT), (RIGHT, OWN)):
                folder = Path(directory) / own
                folder.mkdir()
                layout = Layout(folder, own)
                for ident in (own, peer):
                    layout.update(ident, (Rect(0, 0, 100, 100),))
                layout.move(peer, {"x": 100, "y": 0}, [peer])
                ui = Input(layout, folder, lambda _: None, clipboard_allowed=lambda ident: ident in permissions)
                ui.native, ui.ready, ui.peers = Mock(), True, {peer}
                channel = StubChannel()
                ui.connect(peer, channel)
                nodes.append((ui, channel))
            (a, to_b), (b, to_a) = nodes
            a.receive(RIGHT, live.CONTROL, to_a.messages[-1])
            b.receive(OWN, live.CONTROL, to_b.messages[-1])

            initial = "Texto copiado\ncon acentos: áéí\n"
            with patch.object(clipboard, "read", return_value=initial):
                a.activated(12, a.barriers()[1], (100, 40))
            message = to_b.messages[-1]
            self.assertEqual(message["clipboard"], initial)
            with patch.object(clipboard, "write", return_value=True) as write:
                b.receive(OWN, live.CONTROL, message)
                write.assert_called_once_with(initial)
            self.assertEqual(b.native.post.call_args.args[0], "begin")

            a.switch(OWN, (99, 40))
            updated = "Texto distinto copiado en el notebook."
            with patch.object(clipboard, "read", return_value=updated):
                b.receive(OWN, live.CONTROL, to_b.messages[-1])
            returned = to_a.messages[-1]
            self.assertEqual(returned["clipboard"], updated)
            with patch.object(clipboard, "read", return_value=initial), patch.object(clipboard, "write") as write:
                a.receive(RIGHT, live.CONTROL, returned)
                write.assert_called_once_with(updated)
                a.receive(RIGHT, live.CONTROL, returned)  # the reply is single-use
                write.assert_called_once()

            # Revocation on one side continues to allow pointer handovers.
            permissions.remove(OWN)
            b.clipboard_permission_changed(OWN)
            a.receive(RIGHT, live.CONTROL, to_a.messages[-1])
            with patch.object(clipboard, "read") as read, patch.object(clipboard, "write") as write:
                a.activated(13, a.barriers()[1], (100, 40))
                read.assert_not_called()
                self.assertEqual(to_b.messages[-1], {"kind": "enter", "position": [0, 40]})
                b.receive(OWN, live.CONTROL, message)  # even a stale authorized message is ignored
                write.assert_not_called()


class ClipboardTest(unittest.TestCase):
    def test_wayland_clipboard_preserves_text_and_filters_sensitive_data(self):
        formats = b"text/plain;charset=utf-8\nUTF8_STRING\n"
        text = "Español\ntexto con espacio al final \n"
        with patch.object(clipboard, "read_command", side_effect=[formats, text.encode(), formats]) as command:
            self.assertEqual(clipboard.read(), text)
            self.assertEqual(command.call_args_list[1].args[0], ["--no-newline", "--type", "text/plain;charset=utf-8"])
        with patch.object(clipboard, "read_command", return_value=formats + b"application/x-kde-passwordManagerHint\n") as command:
            self.assertIsNone(clipboard.read())
            command.assert_called_once()
        for value in ("api_key=dummy", "\x00invalid", "a " * net.MAX_TEXT, "\ud800"):
            self.assertFalse(clipboard.safe_text(value))
        with patch.object(clipboard, "read_command", side_effect=[formats, b"api_key=dummy", formats]):
            self.assertIsNone(clipboard.read())
        with patch.object(clipboard.subprocess, "run") as run:
            self.assertFalse(clipboard.write("password=secret"))
            run.assert_not_called()
            self.assertTrue(clipboard.write(text))
            self.assertEqual(run.call_args.kwargs["input"], text.encode())

    def test_handover_frames_fit_the_full_clipboard_text_limit(self):
        text = "a " + "\x01" * (net.MAX_TEXT - 2)
        self.assertTrue(clipboard.safe_text(text))
        payload = json.dumps({"kind": "enter", "position": [1, 2], "clipboardSession": 42,
                              "clipboard": text}).encode()
        framed = live.encode(live.CONTROL, payload)
        self.assertEqual(list(live.Decoder().feed(framed)), [(live.CONTROL, payload)])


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


class AudioTest(unittest.TestCase):
    def test_buffer_bounds_drop_stale_frames_and_insert_silence(self):
        buffer = audio.Jitter()
        self.assertIsNone(buffer.take())
        for index in range(audio.MAX_JITTER + 2):
            buffer.put(bytes([index]) * live.AUDIO_BYTES)
        self.assertEqual(buffer.dropped, 2)
        self.assertEqual(buffer.take()[0], 2)
        for _ in range(audio.MAX_JITTER - 1):
            buffer.take()
        self.assertEqual(buffer.take(), bytes(live.AUDIO_BYTES))
        self.assertEqual(buffer.underruns, 1)

    def test_selection_loop_prevention_and_original_routes_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            router = audio.Router(Path(directory), {"mode": "apps", "applications": ["player"]})
            router.physical, router.loopback = "speakers", Mock()
            router.loopback.poll.return_value = None
            sinks = {"1": "speakers", "2": "headphones", "3": router.virtual}

            def stream(index, sink, app, serial):
                return {"index": index, "sink": sink, "properties": {"application.name": app, "object.serial": serial}}

            selected = stream(5, 2, "player", 50)
            untouched = stream(6, 1, "browser", 60)
            incoming = stream(7, 1, audio.APP, 70)
            with (patch.object(router, "sinks", return_value=sinks),
                  patch.object(audio, "records", return_value=[selected, untouched, incoming]),
                  patch.object(audio, "pactl") as call):
                router.refresh()
                call.assert_called_once_with("move-sink-input", "5", router.virtual)
                self.assertEqual(router.original["5"]["sink"], "headphones")
            router.choices["mode"] = "all"
            router.original.clear()
            with (patch.object(router, "sinks", return_value=sinks),
                  patch.object(audio, "records", return_value=[selected, untouched, incoming]),
                  patch.object(audio, "pactl") as call):
                router.refresh()
                self.assertEqual([entry.args[1] for entry in call.call_args_list], ["5", "6"])
            playback = audio.cat_command(False, router.physical, router.virtual + "_rx")
            self.assertEqual(playback[0], "pacat")
            self.assertIn(f"--device={router.physical}", playback)
            self.assertIn(f"--property=application.name={audio.APP}", playback)
            self.assertIn("--property=node.dont-move=true", playback)
            capture = audio.cat_command(True, router.virtual, router.virtual + "_tx")
            self.assertEqual(capture[0], "pw-cat")
            self.assertEqual(capture[capture.index("--target") + 1], router.virtual)

    def test_audio_frames_travel_in_both_directions_and_close_together(self):
        left_socket, right_socket = socket.socketpair()
        with left_socket, right_socket:
            captured = [[], []]
            ready = [Event(), Event()]

            def receive(index, kind, payload):
                captured[index].append((kind, payload))
                ready[index].set()

            channels = [live.Channel(sock, "audio", lambda: None, lambda *args, i=index: receive(i, *args))
                        for index, sock in enumerate((left_socket, right_socket))]
            jobs = [Thread(target=channel.run) for channel in channels]
            for job in jobs:
                job.start()
            try:
                packets = [bytes([index + 1]) * live.AUDIO_BYTES for index in range(2)]
                for channel, data in zip(channels, packets):
                    self.assertTrue(channel.send_audio(data))
                self.assertTrue(all(event.wait(1) for event in ready))
                self.assertEqual(captured, [[(live.AUDIO, packets[1])], [(live.AUDIO, packets[0])]])
                channels[0].close()
                self.assertTrue(channels[1].closed.wait(1))
            finally:
                for channel in channels:
                    channel.close()
                for job in jobs:
                    job.join(2)

    def test_one_audio_peer_does_not_limit_input_peers(self):
        with tempfile.TemporaryDirectory() as directory:
            node = link.Link(Path(directory), lambda: {}, interfaces=())
            manager = node.desktop
            manager.input.enable = Mock()
            try:
                manager.enable(RIGHT, "audio", {"enabled": True, "automatic": True, "mode": "all", "applications": []})
                with self.assertRaises(ValueError):
                    manager.enable(FAR, "audio", {"enabled": True, "automatic": False, "mode": "all", "applications": []})
                for peer in (RIGHT, FAR):
                    manager.enable(peer, "input", {"enabled": True, "automatic": False})
                self.assertEqual(manager.enabled["input"], {RIGHT, FAR})
            finally:
                node.stop()


if __name__ == "__main__":
    unittest.main()
