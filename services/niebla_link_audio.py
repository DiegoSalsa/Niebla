# SPDX-License-Identifier: MIT
"""PipeWire playback sharing with a dedicated local-only capture bus."""
from collections import deque
import fcntl
import json
import os
import select
import shutil
import subprocess
from threading import Event, Lock, RLock, Thread
from time import monotonic
import uuid

import niebla_core as core
from niebla_link_live import AUDIO, AUDIO_BYTES, CONTROL

PREFIX = "niebla_link_"
APP = "Niebla Link"
FRAME_TIME = 0.01
MAX_JITTER = 6


def pactl(*args):
    return core.command("pactl", *args, timeout=3)


def records(kind):
    value = json.loads(pactl("-f", "json", "list", kind))
    if not isinstance(value, list):
        raise ValueError("PipeWire no devolvió una lista de audio válida.")
    return value


def app_key(stream):
    props = stream.get("properties", {})
    return str(props.get("application.id") or props.get("application.process.binary") or props.get("application.name") or "")


def owned(stream, pids=()):
    props = stream.get("properties", {})
    return (str(props.get("application.name", "")) == APP
            or any(PREFIX in str(props.get(key, "")) for key in ("node.name", "media.name", "object.path"))
            or str(props.get("application.process.id", "")) in {str(pid) for pid in pids})


def identity(stream):
    props = stream.get("properties", {})
    # object.serial stays unique for the lifetime of a PipeWire node.
    return str(props.get("object.serial") or f"{props.get('application.process.id', '')}:{app_key(stream)}:{props.get('media.name', '')}")


def applications():
    result = {}
    try:
        for stream in records("sink-inputs"):
            key = app_key(stream)
            if key and not owned(stream) and len(key) <= 200:
                result[key] = {"key": key, "name": str(stream.get("properties", {}).get("application.name") or key)[:120]}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return sorted(result.values(), key=lambda item: item["name"].casefold())


def options(value):
    if not isinstance(value, dict) or value.get("mode") not in ("all", "apps"):
        raise ValueError("Modo de audio inválido.")
    apps = value.get("applications", [])
    if (not isinstance(apps, list) or len(apps) > 64 or any(not isinstance(item, str) or not item
            or len(item) > 200 or not all(char.isprintable() for char in item) for item in apps)):
        raise ValueError("Selección de aplicaciones inválida.")
    return {"mode": value["mode"], "applications": sorted(set(apps))}


def terminate(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=0.8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=1)
    if process is not None:
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                pipe.close()


class Router:
    def __init__(self, directory, choices):
        self.path = directory / "audio-routing.json"
        self.choices = options(choices)
        self.virtual = PREFIX + uuid.uuid4().hex[:12]
        self.physical = None
        self.loopback = None
        self.pids = set()
        self.original = {}
        self.before = {}
        self.default_changed = False

    @staticmethod
    def sinks():
        return {str(item["index"]): item["name"] for item in records("sinks")}

    def save(self):
        core.write_json(self.path, {"virtual": self.virtual, "physical": self.physical,
                                   "defaultChanged": self.default_changed, "streams": self.original})

    def recover(self):
        saved = core.read_json(self.path, {})
        if not isinstance(saved, dict) or not str(saved.get("virtual", "")).startswith(PREFIX):
            return
        self.restore(saved)
        self.path.unlink(missing_ok=True)

    @staticmethod
    def restore(saved):
        names = Router.sinks()
        virtual, physical = saved.get("virtual"), saved.get("physical")
        current_default = pactl("get-default-sink")
        fallback = physical if physical in names.values() else current_default
        if not fallback or fallback == virtual:
            fallback = next((name for name in names.values() if not name.startswith(PREFIX)), None)
        if saved.get("defaultChanged") and current_default == virtual and fallback:
            pactl("set-default-sink", fallback)
        for stream in records("sink-inputs"):
            previous = saved.get("streams", {}).get(str(stream["index"]))
            if (previous and previous.get("identity") == identity(stream) and names.get(str(stream["sink"])) == virtual):
                destination = previous.get("sink")
                if destination not in names.values() or destination == virtual:
                    destination = fallback
                if destination and destination != virtual:
                    pactl("move-sink-input", str(stream["index"]), destination)

    def start(self, stopped):
        if any(not shutil.which(tool) for tool in ("pactl", "pacat", "pw-loopback", "pw-cat")):
            raise RuntimeError("Faltan las herramientas de PipeWire y su compatibilidad PulseAudio.")
        if self.choices["mode"] == "apps" and not self.choices["applications"]:
            raise ValueError("Selecciona al menos una aplicación de audio.")
        self.recover()
        self.physical = pactl("get-default-sink")
        if not self.physical or self.physical.startswith(PREFIX):
            raise RuntimeError("Selecciona una salida de audio local válida.")
        names = self.sinks()
        self.before = {str(stream["index"]): {"identity": identity(stream), "sink": names.get(str(stream.get("sink")))}
                       for stream in records("sink-inputs") if not owned(stream)}
        capture = {"media.class": "Audio/Sink", "node.name": self.virtual, "node.description": "Niebla Link · Audio local",
                   "node.virtual": True, "audio.position": ["FL", "FR"]}
        playback = {"node.name": self.virtual + "_loopback", "application.name": APP, "node.dont-reconnect": True,
                    "node.dont-move": True}
        self.loopback = subprocess.Popen(["pw-loopback", "-n", self.virtual, "-c", "2", "-m", "[ FL FR ]", "-l", "15",
                                          "--capture-props", json.dumps(capture), "--playback", self.physical,
                                          "--playback-props", json.dumps(playback)], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pids.add(self.loopback.pid)
        deadline = monotonic() + 5
        while self.virtual not in self.sinks().values():
            if stopped.is_set() or self.loopback.poll() is not None or monotonic() > deadline:
                raise RuntimeError("No se pudo crear la salida virtual de Niebla.")
            stopped.wait(0.08)
        self.save()
        if self.choices["mode"] == "all":
            # Save the intent before moving the default; if Link restarts, it can recover it.
            self.default_changed = True
            self.save()
            pactl("set-default-sink", self.virtual)
        self.refresh()

    def refresh(self):
        names = self.sinks()
        if self.physical not in names.values() or self.virtual not in names.values() or self.loopback.poll() is not None:
            raise RuntimeError("La salida de audio local cambió o dejó de estar disponible.")
        if self.default_changed and pactl("get-default-sink") != self.virtual:
            raise RuntimeError("Se cambió la salida predeterminada durante el audio compartido.")
        for stream in records("sink-inputs"):
            current = names.get(str(stream.get("sink")))
            if owned(stream, self.pids):
                if current == self.virtual:
                    raise RuntimeError("Una ruta de retorno de PipeWire entró en la salida compartida.")
                continue
            key, index = app_key(stream), str(stream["index"])
            desired = self.choices["mode"] == "all" or key in self.choices["applications"]
            if current is None:
                continue
            if not desired:
                if current == self.virtual:
                    previous = self.before.get(index, {}).get("sink")
                    pactl("move-sink-input", index, previous if previous in names.values() else self.physical)
                continue
            old = self.original.get(index)
            if old and old["identity"] == identity(stream):
                continue  # user changes to a previously routed stream take precedence
            previous = self.before.get(index)
            original_sink = (previous.get("sink") if previous and previous["identity"] == identity(stream) else self.physical)
            self.original[index] = {"identity": identity(stream), "sink": original_sink if current == self.virtual else current}
            self.save()
            if current != self.virtual:
                try:
                    pactl("move-sink-input", index, self.virtual)
                except subprocess.SubprocessError:
                    self.original.pop(index, None)  # the stream may have just ended
                    self.save()

    def close(self):
        try:
            if self.physical is not None:
                self.restore({"virtual": self.virtual, "physical": self.physical,
                              "defaultChanged": self.default_changed, "streams": self.original})
                self.path.unlink(missing_ok=True)
        finally:
            terminate(self.loopback)


def cat_command(record, target, name):
    if not record:
        # The physical sink is selected by its PulseAudio name, including when Link owns the default sink.
        return ["pacat", "--playback", "--raw", "--rate=48000", "--channels=2", "--format=s16le",
                "--latency-msec=80", "--process-time-msec=10", f"--device={target}",
                f"--property=node.name={name}", f"--property=application.name={APP}",
                "--property=node.dont-reconnect=true", "--property=node.dont-move=true"]
    props = {"node.name": name, "application.name": APP, "media.name": APP,
             "node.dont-reconnect": True, "node.dont-move": True, "stream.capture.sink": True}
    return ["pw-cat", "--record", "--raw", "--rate", "48000", "--channels", "2",
            "--format", "s16", "--latency", "20ms", "--target", target, "--properties", json.dumps(props), "-"]


class Jitter:
    def __init__(self):
        self.lock = Lock()
        self.frames = deque()
        self.dropped = 0
        self.underruns = 0
        self.started = False

    def put(self, data):
        if len(data) != AUDIO_BYTES:
            raise ValueError("Trama PCM inválida.")
        with self.lock:
            if len(self.frames) >= MAX_JITTER:
                self.frames.popleft()
                self.dropped += 1
            self.frames.append(data)

    def take(self):
        with self.lock:
            if not self.started and len(self.frames) < 2:
                return None
            self.started = True
            if self.frames:
                return self.frames.popleft()
            self.underruns += 1
        return bytes(AUDIO_BYTES)


class AudioSession:
    def __init__(self, directory, channel, choices, completed, router=Router):
        self.channel, self.completed = channel, completed
        self.router = router(directory, choices)
        self.jitter = Jitter()
        self.closed = Event()
        self.thread = Thread(target=self.run, daemon=True, name="link-pipewire")
        self.record = self.play = None
        self.streaming = False

    def start(self):
        self.thread.start()

    def close(self):
        self.closed.set()
        self.channel.close()

    def receive(self, kind, frame):
        if kind == AUDIO:
            self.jitter.put(frame)
        elif frame.get("kind") != "audio-ready":
            raise ValueError("Mensaje de audio inválido.")

    def capture(self):
        buffer = bytearray()
        fd = self.record.stdout.fileno()
        os.set_blocking(fd, False)
        try:
            while not self.closed.is_set():
                if not select.select([fd], [], [], 0.1)[0]:
                    continue
                try:
                    chunk = os.read(fd, AUDIO_BYTES * MAX_JITTER)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                buffer.extend(chunk)
                while len(buffer) >= AUDIO_BYTES:
                    if not self.channel.send_audio(bytes(buffer[:AUDIO_BYTES])):
                        return
                    del buffer[:AUDIO_BYTES]
        except OSError:
            pass
        finally:
            self.closed.set()

    def playback(self):
        fd = self.play.stdin.fileno()
        try:
            fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, 4096)
        except OSError:
            pass
        os.set_blocking(fd, False)
        deadline = monotonic()
        try:
            while not self.closed.is_set():
                data = self.jitter.take()
                if data is not None:
                    try:
                        # One frame is smaller than PIPE_BUF; a full pipe drops
                        # a frame rather than accumulating many milliseconds.
                        if os.write(fd, data) != len(data):
                            break
                    except BlockingIOError:
                        pass
                deadline += FRAME_TIME
                now = monotonic()
                if deadline < now - FRAME_TIME:
                    deadline = now
                self.closed.wait(max(0, deadline - now))
        except OSError:
            pass
        finally:
            self.closed.set()

    def run(self):
        message = ""
        workers = []
        try:
            self.router.start(self.closed)
            if self.closed.is_set():
                return
            self.record = subprocess.Popen(cat_command(True, self.router.virtual, self.router.virtual + "_tx"),
                                           stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.play = subprocess.Popen(cat_command(False, self.router.physical, self.router.virtual + "_rx"),
                                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.router.pids.update((self.record.pid, self.play.pid))
            self.channel.send({"kind": "audio-ready"})
            self.streaming = True
            workers = [Thread(target=operation, daemon=True) for operation in (self.capture, self.playback)]
            for worker in workers:
                worker.start()
            while not self.closed.wait(0.75) and not self.channel.closed.is_set():
                if self.record.poll() is not None or self.play.poll() is not None:
                    raise RuntimeError("PipeWire interrumpió la transmisión.")
                self.router.refresh()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            message = str(error)
        finally:
            self.streaming = False
            self.closed.set()
            for worker in workers:
                worker.join(timeout=0.3)
            try:
                terminate(self.record)
                terminate(self.play)
                self.router.close()
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                message = message or str(error)
            self.channel.close()
            self.completed(self, message)
