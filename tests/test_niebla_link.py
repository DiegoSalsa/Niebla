# SPDX-License-Identifier: MIT
import base64
from hashlib import sha256
from ipaddress import IPv4Interface
import json
import os
from pathlib import Path
import select
import shlex
import signal
import socket
import struct
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

import niebla_link as link
import niebla_link_discovery as discovery
import niebla_link_projects as projects
import niebla_link_settings as settings_sync
import niebla_link_terminal as terminal
import niebla_link_transport as net
import niebla_link_wake as wake


def available_ports():
    for _ in range(30):
        with socket.socket() as public, socket.socket() as private:
            public.bind(("0.0.0.0", 0))
            port = public.getsockname()[1]
            try:
                private.bind(("0.0.0.0", port + 1))
            except (OSError, OverflowError):
                continue
            return port
    raise RuntimeError("No hay dos puertos TCP consecutivos libres para la prueba.")


class DiscoveryTest(unittest.TestCase):
    def test_broadcast_advertises_the_public_identity_and_name(self):
        identity = "A" * 52
        packet = discovery.beacon(identity, "notebook")
        self.assertEqual(discovery.parse_beacon(packet), (identity, "notebook"))
        self.assertIsNone(discovery.parse_beacon(discovery.beacon("invalid", "notebook")))
        self.assertIsNone(discovery.parse_beacon(packet + b"\n"))
        self.assertIsNone(discovery.parse_beacon(packet + b"x" * 200))

    def test_unicast_dns_sd_requires_the_advertised_ipv4_address(self):
        identity = "A" * 52
        question = discovery.WIRE_NAME + struct.pack("!HH", 12, 1)
        instance = bytes([len(identity)]) + identity.encode() + b"\xc0\x0c"
        host = b"\x02pc\x05local\0"

        def record(name, kind, data):
            return name + struct.pack("!HHIH", kind, 1, 10, len(data)) + data

        response = (struct.pack("!6H", 143, 0x8400, 1, 3, 0, 0) + question
                    + record(b"\xc0\x0c", 12, instance)
                    + record(instance, 33, struct.pack("!HHH", 0, 0, 42771) + host)
                    + record(host, 1, socket.inet_aton("192.0.2.9")))
        self.assertEqual(discovery.parse_reply(response, 143, "192.0.2.9"),
                         [(identity, "pc.local", "192.0.2.9", 42771)])
        self.assertEqual(discovery.parse_reply(response, 143, "192.0.2.10"), [])
        self.assertEqual(discovery.parse_reply(response, 144, "192.0.2.9"), [])


class LinkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.port = available_ports()
        self.a = self.start("a", "127.0.0.2")
        self.b = self.start("b", "127.0.0.3")
        self.advertise()

    def start(self, name, address):
        node = link.Link(self.root / name, lambda: link.numeric_readings({"cpu": 0, "ram": 25.5}),
                         address=address, port=self.port, interfaces=[IPv4Interface(f"{address}/8")])
        node.start()
        self.addCleanup(node.stop)
        return node

    def advertise(self):
        self.a.discovery_event(self.b.id, "lan", (self.b.address, self.port, "B"))
        self.b.discovery_event(self.a.id, "lan", (self.a.address, self.port, "A"))

    def restart_a(self):
        self.a.stop()
        self.a = self.start("a", "127.0.0.2")
        self.advertise()

    def pair(self):
        self.a.pair(self.b.id, self.b.id)
        self.b.pair(self.a.id, self.a.id)

    def test_mutual_trust_and_permissions(self):
        with self.assertRaises(ValueError):
            self.a.pair(self.b.id, self.a.id)
        self.a.pair(self.b.id, self.b.id)
        with self.assertRaises((OSError, ValueError)):
            self.a.request(self.b.id, "GET", "/v1/status")
        self.b.pair(self.a.id, self.a.id)
        self.a.request(self.b.id, "GET", "/v1/status")
        for path in ("/v1/clipboard", "/v1/file", "/v1/metrics"):
            with self.assertRaises(net.Rejected) as denied:
                self.a.request(self.b.id, "GET", path)
            self.assertEqual(denied.exception.code, 403)
        self.b.local("allow", self.a.id, "metrics")
        readings = self.a.request(self.b.id, "GET", "/v1/metrics")
        self.assertEqual(readings, {"cpu": 0, "ram": 25.5, "gpu": None})
        self.b.local("revoke", self.a.id, "metrics")
        with self.assertRaises(net.Rejected):
            self.a.request(self.b.id, "GET", "/v1/metrics")
        self.b.local("forget", self.a.id, "")
        with self.assertRaises((OSError, ValueError)):
            self.a.request(self.b.id, "GET", "/v1/status")

    def test_clipboard_is_bidirectional_ephemeral_and_filtered(self):
        self.pair()
        value = "Texto público con acentos y un salto.\n"
        for sender, receiver in ((self.a, self.b), (self.b, self.a)):
            receiver.local("allow", sender.id, "clipboard")
            sender.request(receiver.id, "POST", "/v1/clipboard", json.dumps(value).encode())
            self.assertEqual(receiver.take_text(sender.id), value)
            self.assertEqual(receiver.take_text(sender.id), "")
            with self.assertRaises(net.Rejected) as denied:
                sender.request(receiver.id, "POST", "/v1/clipboard", b'"api_key=dummy"')
            self.assertEqual(denied.exception.code, 422)
            self.assertEqual(receiver.take_text(sender.id), "")
            sender.request(receiver.id, "POST", "/v1/clipboard", json.dumps(value).encode())
            receiver.local("revoke", sender.id, "clipboard")
            receiver.local("allow", sender.id, "clipboard")
            self.assertEqual(receiver.take_text(sender.id), "")

    def test_outgoing_deadline_releases_worker_while_response_is_pending(self):
        self.pair()
        self.b.local("allow", self.a.id, "clipboard")
        response_started = Event()
        resume_response = Event()
        worker_finished = Event()
        job = ("sendText", self.b.id)
        original_respond = net.Request.respond
        original_request = self.a.request
        original_work = self.a.work

        def delay_body(request, code, value):
            if request.path != "/v1/clipboard":
                return original_respond(request, code, value)
            end_headers = request.end_headers

            def pause_after_headers():
                end_headers()
                response_started.set()
                resume_response.wait(5)

            with patch.object(request, "end_headers", side_effect=pause_after_headers):
                return original_respond(request, code, value)

        def track_work(*args):
            try:
                original_work(*args)
            finally:
                worker_finished.set()

        def short_deadline(*args, **kwargs):
            return original_request(*args, **(kwargs | {"deadline": monotonic() + 1}))

        with (patch.object(net.Request, "respond", delay_body),
              patch.object(self.a, "request", short_deadline),
              patch.object(self.a, "work", track_work)):
            try:
                self.a.local(*job, "Texto de prueba para Niebla Link.")
                self.assertTrue(response_started.wait(2))
                self.assertTrue(worker_finished.wait(3), "El trabajador siguió esperando el cuerpo HTTP")
                self.assertNotIn(job, self.a.jobs)
                self.assertEqual(self.a.events[self.b.id], "La solicitud agotó el tiempo disponible.")
            finally:
                resume_response.set()
        self.assertEqual(self.a.request(self.b.id, "GET", "/v1/status"), {})

    def test_stopping_link_interrupts_a_pending_continuity_request(self):
        self.pair()
        started, resume, finished = Event(), Event(), Event()
        original = net.Request.respond

        def delayed(request, code, value):
            started.set()
            resume.wait(10)
            return original(request, code, value)

        def client():
            try:
                self.a.request(self.b.id, "GET", "/v1/status", deadline=monotonic() + 60, response_timeout=60)
            except (OSError, ValueError):
                pass
            finally:
                finished.set()

        with patch.object(net.Request, "respond", delayed):
            worker = Thread(target=client, daemon=True)
            worker.start()
            try:
                self.assertTrue(started.wait(3))
                self.a.stop()
                self.assertTrue(finished.wait(2))
            finally:
                resume.set()

    def test_files_are_complete_and_never_overwrite(self):
        self.pair()
        self.b.local("allow", self.a.id, "files")
        source = self.root / "medición.dat"
        data = bytes(range(256)) * 1300
        source.write_bytes(data)
        self.a.send_file(self.b.id, str(source))
        self.a.send_file(self.b.id, str(source))
        self.assertEqual((self.b.inbox / source.name).read_bytes(), data)
        self.assertEqual([file.read_bytes() for file in self.b.inbox.iterdir()], [data, data])
        source.write_bytes(b"-----BEGIN PRIVATE KEY-----")
        with self.assertRaises(net.Rejected):
            self.a.send_file(self.b.id, str(source))
        self.assertEqual(len(list(self.b.inbox.iterdir())), 2)

    def test_authorization_survives_disconnect_but_readings_clear(self):
        self.pair()
        self.b.local("allow", self.a.id, "metrics")
        self.a.request(self.b.id, "GET", "/v1/metrics")
        self.a.discovery_event(self.b.id, "lan", None)
        self.assertFalse(self.a.state()["devices"][0]["available"])
        with self.assertRaises(ValueError):
            self.a.request(self.b.id, "GET", "/v1/metrics")
        previous_id = self.b.id
        self.b.stop()
        self.b = self.start("b", "127.0.0.3")
        self.advertise()
        self.assertEqual(self.b.id, previous_id)
        self.assertEqual(self.a.request(self.b.id, "GET", "/v1/metrics")["ram"], 25.5)

    def test_settings_sync_conflicts_resolution_and_revocation(self):
        class Desktop:
            def __init__(self, profile):
                self.profile = profile

            def read(self, category):
                return self.profile

            def write(self, category, value):
                self.profile = settings_sync.validate(category, value)

        self.pair()
        self.a.settings.backend = Desktop("cotidiano")
        self.b.settings.backend = Desktop("desarrollo")
        for local, remote in ((self.a, self.b), (self.b, self.a)):
            local.local("allow", remote.id, "settings")
            local.local("settingsOptions", remote.id, json.dumps({"categories": ["active"], "automatic": True}))
        with self.assertRaises(net.Rejected):
            self.a.request(self.b.id, "POST", "/v1/settings", json.dumps({"category": "weather"}).encode())

        def sync(action="syncSettings", value='["active"]'):
            return self.a.exchange_settings(self.b.id, value, action == "resolveSettings", self.a.ticket(self.b.id, None))

        sync()
        self.assertEqual(self.a.settings.backend.profile, "cotidiano")
        self.assertEqual(self.b.settings.backend.profile, "desarrollo")
        self.assertIn("active", self.a.settings.view()[self.b.id])
        first = {"category": "active", "choice": "local", "local": "cotidiano", "remote": "desarrollo"}
        self.b.settings.backend.profile = "ahorro"
        sync("resolveSettings", json.dumps(first))
        self.assertEqual(self.b.settings.backend.profile, "ahorro")
        sync("resolveSettings", json.dumps(first | {"remote": "ahorro"}))
        self.assertEqual(self.b.settings.backend.profile, "cotidiano")
        self.b.settings.backend.profile = "ahorro"
        sync()
        self.assertEqual(self.a.settings.backend.profile, "ahorro")
        self.a.settings.backend.profile = "desarrollo"
        self.a.auto_settings(monotonic())
        deadline = monotonic() + 5
        while ("syncSettings", self.b.id) in self.a.jobs and monotonic() < deadline:
            Event().wait(0.05)
        self.assertEqual(self.b.settings.backend.profile, "desarrollo")
        self.b.local("revoke", self.a.id, "settings")
        with self.assertRaises(net.Rejected):
            sync()

    def test_settings_conflict_persists_and_revalidates_after_restart(self):
        class Desktop:
            def __init__(self, profile):
                self.profile = profile

            def read(self, category):
                return self.profile

            def write(self, category, value):
                self.profile = settings_sync.validate(category, value)

        self.pair()
        self.a.settings.backend = Desktop("cotidiano")
        self.b.settings.backend = Desktop("cotidiano")
        for local, remote in ((self.a, self.b), (self.b, self.a)):
            local.local("allow", remote.id, "settings")
            local.local("settingsOptions", remote.id, json.dumps({"categories": ["active"], "automatic": True}))

        def sync(local=None, remote=None, resolution=None):
            local = local or self.a
            remote = remote or self.b
            return local.exchange_settings(remote.id, json.dumps(resolution or ["active"]), resolution is not None,
                                           local.ticket(remote.id, None))

        sync()
        # Upgrade the old plain baseline format without losing its history.
        baseline = self.a.settings.baselines
        link.core.write_json(self.a.settings.path, baseline)
        self.restart_a()
        self.assertEqual(self.a.settings.baselines, baseline)
        self.a.settings.backend = Desktop("desarrollo")
        self.b.settings.backend.profile = "ahorro"
        sync()
        stale = self.a.settings.view()[self.b.id]["active"].copy()
        self.assertEqual(self.a.settings.path.stat().st_mode & 0o777, 0o600)
        self.restart_a()
        self.a.settings.backend = Desktop("desarrollo")
        self.assertEqual(self.a.state()["devices"][0]["settingsConflicts"]["active"], stale)
        # Returning to the old baseline must not silently resolve a conflict,
        # even when the other device initiates the ordinary synchronization.
        self.b.settings.backend.profile = "cotidiano"
        sync(self.b, self.a)
        self.assertEqual(self.b.settings.backend.profile, "cotidiano")
        sync(resolution={"category": "active", "choice": "local", **stale})
        self.assertEqual(self.b.settings.backend.profile, "cotidiano")
        sync()
        fresh = self.a.settings.view()[self.b.id]["active"]
        self.assertEqual(fresh, {"local": "desarrollo", "remote": "cotidiano"})
        sync(resolution={"category": "active", "choice": "remote", **fresh})
        self.assertEqual(self.a.settings.backend.profile, "cotidiano")
        self.restart_a()
        self.assertFalse(self.a.state()["devices"][0]["settingsConflicts"])
        self.assertEqual(self.a.settings.baselines[self.b.id]["active"], settings_sync.fingerprint("cotidiano"))
        self.a.settings.backend = Desktop("desarrollo")
        self.b.settings.backend.profile = "ahorro"
        sync()
        self.assertTrue(self.a.settings.view()[self.b.id])
        self.a.local("forget", self.b.id, "")
        self.restart_a()
        self.assertNotIn(self.b.id, self.a.settings.view())

    def test_interactive_terminal_and_immediate_revocation(self):
        self.pair()
        dimensions = {"rows": 24, "columns": 80}

        def call(action, data):
            return self.a.request(self.b.id, "POST", "/v1/terminal/" + action, json.dumps(data).encode())

        with self.assertRaises(net.Rejected):
            call("open", dimensions)
        self.b.local("allow", self.a.id, "terminal")
        with patch.object(link.core, "HOME", self.root):
            token = call("open", dimensions)["session"]
        process = self.b.terminals.sessions[token].process
        data = {"session": token, **dimensions, "input": base64.b64encode(
            b"test -t 0 && printf '\\116\\111\\105\\102\\114\\101\\040\\120\\124\\131\\n'\n").decode()}
        output = b""
        deadline = monotonic() + 5
        while b"NIEBLA PTY" not in output and monotonic() < deadline:
            result = call("exchange", data)
            output += base64.b64decode(result["output"])
            data["input"] = ""
        self.assertIn(b"NIEBLA PTY", output)
        self.b.local("revoke", self.a.id, "terminal")
        self.assertFalse(self.b.terminals.sessions)
        self.assertIsNotNone(process.poll())
        with self.assertRaises(net.Rejected):
            call("exchange", data)

    def terminal_jobs(self):
        self.pair()
        self.b.local("allow", self.a.id, "terminal")
        dimensions = {"rows": 24, "columns": 80}

        def call(action, data):
            return self.a.request(self.b.id, "POST", "/v1/terminal/" + action, json.dumps(data).encode())

        with patch.object(link.core, "HOME", self.root):
            token = call("open", dimensions)["session"]
        background, detached = self.root / "background.pid", self.root / "detached.pid"
        daemon = "\n".join(("import os, time", "from pathlib import Path", "if os.fork(): os._exit(0)",
                            "os.setsid()", "if os.fork(): os._exit(0)",
                            f"Path({str(detached)!r}).write_text(str(os.getpid()))", "time.sleep(120)"))
        command = (f"sleep 120 & printf '%s' $! > {shlex.quote(str(background))}; "
                   f"/usr/bin/python3 -c {shlex.quote(daemon)}\n")
        call("exchange", {"session": token, **dimensions, "input": base64.b64encode(command.encode()).decode()})
        deadline = monotonic() + 5
        def ready(path):
            return path.exists() and path.read_text().strip().isdigit()

        while not (ready(background) and ready(detached)) and monotonic() < deadline:
            Event().wait(0.05)
        self.assertTrue(ready(background) and ready(detached), "No se iniciaron los trabajos remotos")
        descriptors = []
        for path in (background, detached):
            descriptor = os.pidfd_open(int(path.read_text()))

            def cleanup(fd=descriptor):
                try:
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    os.close(fd)

            self.addCleanup(cleanup)
            self.assertFalse(select.select([descriptor], [], [], 0)[0])
            descriptors.append(descriptor)
        unrelated = subprocess.Popen(["sleep", "120"], start_new_session=True)

        def cleanup_unrelated():
            if unrelated.poll() is None:
                unrelated.terminate()
            unrelated.wait(timeout=2)

        self.addCleanup(cleanup_unrelated)
        return token, descriptors, unrelated

    def assert_terminal_jobs_closed(self, token, descriptors, unrelated):
        for descriptor in descriptors:
            self.assertTrue(select.select([descriptor], [], [], 2)[0], "Un descendiente remoto siguió ejecutándose")
        self.assertNotIn(token, self.b.terminals.sessions)
        self.assertIsNone(unrelated.poll(), "La limpieza afectó un proceso ajeno")

    def test_revoking_terminal_kills_background_and_detached_descendants(self):
        token, descriptors, unrelated = self.terminal_jobs()
        self.b.local("revoke", self.a.id, "terminal")
        self.assert_terminal_jobs_closed(token, descriptors, unrelated)

    def test_disconnected_terminal_kills_background_and_detached_descendants(self):
        token, descriptors, unrelated = self.terminal_jobs()
        self.b.terminals.expire(monotonic() + terminal.IDLE_TIMEOUT + 1)
        self.assert_terminal_jobs_closed(token, descriptors, unrelated)

    def test_project_continuity_preserves_conflicts_and_never_deletes(self):
        self.pair()
        a, b = self.root / "project-a", self.root / "project-b"
        for root in (a, b):
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("ignored.txt\n")
            (root / "equal.txt").write_text("base\n")
        large = b"Niebla working source file\n" * 40000
        (a / "source.txt").write_bytes(large)
        (b / "other.txt").write_text("otro\n")
        (a / "different.txt").write_text("edicion local\n")
        (b / "different.txt").write_text("edicion remota\n")
        (a / ".env").write_text("password=example\n")
        (a / "ignored.txt").write_text("ignored\n")
        (a / "credential.txt").write_text("password=example\n")
        (a / "symlink.txt").symlink_to(b / "other.txt")
        with patch.object(link.core, "DATA", self.root / "registry"):
            for local, remote, root in ((self.a, self.b, a), (self.b, self.a, b)):
                local.local("allow", remote.id, "projects")
                local.local("shareProject", remote.id, json.dumps({"project": "work", "path": str(root)}))

        def sync(action="syncProject", value="work"):
            return self.a.exchange_project(self.b.id, action, value, self.a.ticket(self.b.id, None))

        sync()
        self.assertEqual((b / "source.txt").read_bytes(), large)
        self.assertEqual((a / "other.txt").read_text(), "otro\n")
        self.assertEqual((b / "different.txt").read_text(), "edicion remota\n")
        for name in (".env", "ignored.txt", "credential.txt", "symlink.txt"):
            self.assertFalse((b / name).exists())
        self.assertIn("different.txt", self.a.projects.view()[self.b.id]["work"])
        conflict = self.a.projects.view()[self.b.id]["work"]["different.txt"]
        sync("resolveProject", json.dumps({"project": "work", "path": "different.txt", "choice": "local", **conflict}))
        self.assertEqual((b / "different.txt").read_text(), "edicion local\n")
        self.assertEqual(len(list((self.b.directory / "project-conflicts").iterdir())), 1)
        (a / "equal.txt").write_text("cambio A\n")
        (b / "equal.txt").write_text("cambio B\n")
        (a / "source.txt").unlink()
        sync()
        self.assertEqual((b / "source.txt").read_bytes(), large)
        self.assertFalse((a / "source.txt").exists())
        conflicts = self.a.projects.view()[self.b.id]["work"]
        self.assertIn("equal.txt", conflicts)
        self.assertIn("source.txt", conflicts)
        sync("resolveProject", json.dumps({"project": "work", "path": "source.txt", "choice": "remote", **conflicts["source.txt"]}))
        self.assertEqual((a / "source.txt").read_bytes(), large)
        with patch.object(link.core, "spawn") as spawn:
            sync("openProject")
            self.assertEqual(spawn.call_args.args[-2:], ("--continuity", str(b)))
        with self.assertRaises(ValueError):
            projects.path_in(a, "../other.txt")
        self.b.local("revoke", self.a.id, "projects")
        with self.assertRaises(net.Rejected):
            sync()

    def test_project_limits_negotiate_and_reject_an_oversized_union(self):
        self.pair()
        a, b = self.root / "quota-a", self.root / "quota-b"
        a.mkdir()
        b.mkdir()
        (a / "a.txt").write_text("left")
        (b / "b.txt").write_text("right")

        def configure(local, remote, files, total):
            local.local("projectLimits", remote.id, json.dumps({"project": "quota", "limits": {
                "files": files, "totalBytes": total}}))

        with patch.object(link.core, "DATA", self.root / "quota-registry"):
            for local, remote, root in ((self.a, self.b, a), (self.b, self.a, b)):
                local.local("allow", remote.id, "projects")
                local.local("shareProject", remote.id, json.dumps({"project": "quota", "path": str(root)}))
        self.assertEqual(self.a.state()["devices"][0]["sharedProjects"][0]["limits"], projects.DEFAULT_LIMITS)
        with self.assertRaises(ValueError):
            configure(self.a, self.b, projects.HARD_MAX_FILES + 1, projects.MIN_TOTAL)
        configure(self.a, self.b, 3, 2 * projects.MIN_TOTAL)
        configure(self.b, self.a, 1, projects.MIN_TOTAL)

        def sync():
            return self.a.exchange_project(self.b.id, "syncProject", "quota", self.a.ticket(self.b.id, None))

        with self.assertRaises(net.Rejected) as rejected:
            sync()
        self.assertEqual(rejected.exception.code, 413)
        self.assertFalse((a / "b.txt").exists())
        self.assertFalse((b / "a.txt").exists())
        configure(self.b, self.a, 3, projects.MIN_TOTAL)
        sync()
        self.assertEqual((a / "b.txt").read_text(), "right")
        self.assertEqual((b / "a.txt").read_text(), "left")
        (a / "a.txt").write_bytes(b"a" * 600000)
        (b / "b.txt").write_bytes(b"b" * 600000)
        with self.assertRaises(net.Rejected) as rejected:
            sync()
        self.assertEqual(rejected.exception.code, 413)
        self.assertEqual((a / "b.txt").read_text(), "right")
        self.assertEqual((b / "a.txt").read_text(), "left")
        configure(self.b, self.a, 1200, 3 * 1024 ** 3)
        self.assertEqual(self.b.state()["devices"][0]["sharedProjects"][0]["limits"]["files"], 1200)
        restarted = link.Link(self.b.directory, lambda: {}, address=self.b.address, port=self.port,
                              interfaces=self.b.interfaces)
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted.state()["devices"][0]["sharedProjects"][0]["limits"],
                         {"files": 1200, "totalBytes": 3 * 1024 ** 3})

    def test_direct_project_writes_cannot_bypass_receiver_limits(self):
        self.pair()
        root = self.root / "receiver-quota"
        root.mkdir()
        (root / "first.txt").write_bytes(b"a" * (projects.MIN_TOTAL - 4))
        self.b.local("allow", self.a.id, "projects")
        with patch.object(link.core, "DATA", self.root / "direct-registry"):
            self.b.local("shareProject", self.a.id, json.dumps({"project": "quota", "path": str(root),
                "limits": {"files": 2, "totalBytes": projects.MIN_TOTAL}}))
        offered = {"files": projects.HARD_MAX_FILES, "totalBytes": projects.HARD_MAX_TOTAL}
        manifest = self.a.request(self.b.id, "POST", "/v1/projects/manifest", json.dumps({"project": "quota", "limits": offered}).encode())
        self.assertEqual(manifest["limits"], {"files": 2, "totalBytes": projects.MIN_TOTAL})

        def write(name, payload):
            entry = {"digest": sha256(payload).hexdigest(), "size": len(payload), "executable": False}
            return self.a.request(self.b.id, "POST", "/v1/projects/write", payload, headers={
                "X-Niebla-Project": "quota", "X-Niebla-Relative": name, "X-Niebla-Previous": "null",
                "X-Niebla-Entry": json.dumps(entry), "X-Niebla-Limits": json.dumps(offered)})

        with self.assertRaises(net.Rejected) as rejected:
            write("oversize.txt", b"12345")
        self.assertEqual(rejected.exception.code, 413)
        self.assertFalse((root / "oversize.txt").exists())
        write("second.txt", b"1234")
        with self.assertRaises(net.Rejected) as rejected:
            write("too-many.txt", b"")
        self.assertEqual(rejected.exception.code, 413)
        self.assertFalse((root / "too-many.txt").exists())
        self.b.local("projectLimits", self.a.id, json.dumps({"project": "quota", "limits": {
            "files": 3, "totalBytes": 2 * projects.MIN_TOTAL}}))
        with self.assertRaises(net.Rejected) as rejected:
            self.a.request(self.b.id, "POST", "/v1/projects/write", b"bad", headers={
                "X-Niebla-Project": "quota", "X-Niebla-Relative": "new-dir/invalid.txt", "X-Niebla-Previous": "null",
                "X-Niebla-Entry": json.dumps({"digest": sha256(b"yes").hexdigest(), "size": 3, "executable": False}),
                "X-Niebla-Limits": json.dumps(offered)})
        self.assertEqual(rejected.exception.code, 409)
        self.assertFalse((root / "new-dir").exists())

    def test_project_conflicts_persist_and_never_resolve_a_stale_choice(self):
        self.pair()
        a, b = self.root / "persist-a", self.root / "persist-b"
        for directory in (a, b):
            directory.mkdir()
            (directory / "work.txt").write_text("base")
            (directory / "missing.txt").write_text("keep")
        with patch.object(link.core, "DATA", self.root / "persist-registry"):
            for local, remote, directory in ((self.a, self.b, a), (self.b, self.a, b)):
                local.local("allow", remote.id, "projects")
                local.local("shareProject", remote.id, json.dumps({"project": "persist", "path": str(directory)}))

        def sync(local=None, remote=None, resolution=None):
            local = local or self.a
            remote = remote or self.b
            return local.exchange_project(remote.id, "resolveProject" if resolution else "syncProject",
                                          json.dumps(resolution) if resolution else "persist", local.ticket(remote.id, None))

        sync()
        baseline = self.a.projects.baselines
        link.core.write_json(self.a.projects.path, baseline)
        self.restart_a()
        self.assertEqual(self.a.projects.baselines, baseline)
        (a / "work.txt").write_text("local")
        (b / "work.txt").write_text("remote")
        (a / "missing.txt").unlink()
        sync()
        stale = self.a.projects.view()[self.b.id]["persist"]
        self.assertEqual(set(stale), {"work.txt", "missing.txt"})
        self.assertEqual(self.a.projects.path.stat().st_mode & 0o777, 0o600)
        self.restart_a()
        self.assertEqual(self.a.state()["devices"][0]["projectConflicts"]["persist"], stale)
        (b / "work.txt").write_text("base")
        sync(self.b, self.a)
        self.assertEqual((b / "work.txt").read_text(), "base")
        sync(resolution={"project": "persist", "path": "work.txt", "choice": "local", **stale["work.txt"]})
        self.assertEqual((b / "work.txt").read_text(), "base")
        sync()
        fresh = self.a.projects.view()[self.b.id]["persist"]
        sync(resolution={"project": "persist", "path": "missing.txt", "choice": "local", **fresh["missing.txt"]})
        self.assertFalse((a / "missing.txt").exists())
        self.assertEqual((b / "missing.txt").read_text(), "keep")
        sync(resolution={"project": "persist", "path": "missing.txt", "choice": "remote", **fresh["missing.txt"]})
        self.assertEqual((a / "missing.txt").read_text(), "keep")
        sync(resolution={"project": "persist", "path": "work.txt", "choice": "local", **fresh["work.txt"]})
        self.assertEqual((b / "work.txt").read_text(), "local")
        self.assertTrue(any(path.read_text() == "base" for path in (self.b.directory / "project-conflicts").iterdir()))
        self.restart_a()
        self.assertFalse(self.a.state()["devices"][0]["projectConflicts"])
        (a / "work.txt").write_text("nuevo local")
        (b / "work.txt").write_text("nuevo remoto")
        sync()
        self.assertTrue(self.a.projects.view()[self.b.id]["persist"])
        self.a.local("unshareProject", self.b.id, "persist")
        self.restart_a()
        self.assertFalse(self.a.state()["devices"][0]["projectConflicts"])

    def test_detected_project_conflicts_survive_a_later_failed_transfer(self):
        root, other, state = self.root / "failed-local", self.root / "failed-remote", self.root / "failed-state"
        for path in (root, other, state):
            path.mkdir()
        (root / "different.txt").write_text("local")
        (other / "different.txt").write_text("remote")
        (root / "new.txt").write_text("new")
        store = projects.Projects(state)
        remote = projects.manifest(other, lambda: None)

        def upload(*_args):
            raise OSError("Simulated disconnect")

        with self.assertRaises(OSError):
            store.synchronize(self.b.id, "failed", root, lambda *_args: remote, lambda *_args: None,
                              upload, lambda: None)
        reopened = projects.Projects(state)
        self.assertIn("different.txt", reopened.view()[self.b.id]["failed"])

    def test_wake_info_is_authorized_and_persists_for_offline_peer(self):
        self.pair()
        targets = [{"mac": "02:11:22:33:44:55", "address": "192.0.2.9/24"}]
        self.assertEqual(self.a.request(self.b.id, "GET", "/v1/status"), {})
        self.b.local("allow", self.a.id, "wake")
        with patch.object(self.b.wake_info, "get", return_value=targets):
            self.a.work("monitor", self.b.id, "", self.a.ticket(self.b.id, None))
        self.assertTrue(self.a.state()["devices"][0]["canWake"])
        self.a.discovery_event(self.b.id, "lan", None)
        with patch.object(wake, "send", return_value=1) as send:
            self.a.work("wake", self.b.id, "", self.a.ticket(self.b.id, None))
            self.assertEqual(send.call_args.args[0], targets)
        self.b.local("revoke", self.a.id, "wake")
        self.advertise()
        self.a.work("monitor", self.b.id, "", self.a.ticket(self.b.id, None))
        self.assertFalse(self.a.state()["devices"][0]["canWake"])

    def test_wake_magic_packet_is_sent_only_on_matching_lan(self):
        targets = [{"mac": "02:11:22:33:44:55", "address": "192.0.2.9/24"}]
        packet = b"\xff" * 6 + bytes.fromhex("021122334455") * 16
        self.assertEqual(wake.magic_packet(targets[0]["mac"]), packet)
        with patch.object(wake.socket, "socket") as factory:
            self.assertEqual(wake.send(targets, [IPv4Interface("192.0.2.21/24")]), 1)
            connection = factory.return_value.__enter__.return_value
            connection.sendto.assert_called_once_with(packet, ("192.0.2.255", 9))
        with self.assertRaises(ValueError):
            wake.send(targets, [IPv4Interface("198.51.100.21/24")])


if __name__ == "__main__":
    unittest.main()
