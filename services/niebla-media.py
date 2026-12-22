#!/usr/bin/python3
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from gi.repository import Gio, GLib

SERVICE = "org.niebla.Media"
OBJECT = "/org/niebla/Media"
PLAYER = "org.mpris.MediaPlayer2.Player"
SPOTIFY = {name: "org.mpris.MediaPlayer2." + name for name in ("swiftify", "materialfy")}
PLAYER_OBJECT = "/org/mpris/MediaPlayer2"
PROPERTIES = "org.freedesktop.DBus.Properties"
BANDS = 14
SILENCE = [0] * BANDS
CAVA = shutil.which("cava") or shutil.which(str(Path.home() / ".local/bin/cava"))
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "materialfy/Materialfy/lyrics"

INTROSPECTION = """
<node><interface name="org.niebla.Media">
<method name="Tick"><arg name="pid" type="s" direction="in"/></method>
<method name="Release"/>
<method name="FindLyrics"/>
<property name="Bands" type="ai" access="read"/>
<property name="SpectrumActive" type="b" access="read"/>
<property name="Lyrics" type="s" access="read"/>
<property name="LyricsState" type="s" access="read"/>
<property name="Cover" type="s" access="read"/>
</interface></node>
"""


def pulse_list(kind):
    result = subprocess.run(["/usr/bin/pactl", "-f", "json", "list", kind],
                            check=True, capture_output=True, timeout=1)
    return json.loads(result.stdout)

def native_stream_owner(properties):
    client_id = properties.get("client.id", "")
    if not str(client_id).isdigit() or properties.get("application.name") != "Spotify":
        return None
    result = subprocess.run(["/usr/bin/pw-dump", str(client_id)], check=True, capture_output=True, timeout=1)
    for client in json.loads(result.stdout):
        if client.get("id") == int(client_id) and client.get("type") == "PipeWire:Interface:Client":
            attributes = client["info"]["props"]
            if attributes.get("application.process.binary") == "soloist":
                return str(attributes.get("pipewire.sec.pid", ""))
    return None

def audio_stream(pid):
    if pid <= 0:
        return None
    try:
        pids = {str(pid)}
        for task in Path(f"/proc/{pid}/task").glob("*"):
            try:
                for child in (task / "children").read_text().split():
                    if Path(f"/proc/{child}/comm").read_text().strip() == "soloist":
                        pids.add(child)
            except OSError:
                continue
        entries = pulse_list("sink-inputs")
        stream = next((entry for entry in entries if not entry.get("corked") and (
            entry["properties"].get("application.process.id") in pids
            or native_stream_owner(entry["properties"]) in pids)), None)
        if stream is None:
            return None
        serial = str(stream["properties"].get("object.serial", ""))
        if serial.isdigit():
            return serial
    except (subprocess.SubprocessError, OSError, ValueError, KeyError):
        pass
    return None


def read_lyrics(track_id):
    if not re.fullmatch(r"[A-Za-z0-9]{22}", track_id):
        return ""
    name = hashlib.sha1(f"10|{track_id}".encode()).hexdigest() + ".json"
    try:
        descriptor = os.open(CACHE / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(descriptor, "rb") as data:
            content = data.read(2_000_000)
        lyrics = json.loads(content)
        if not lyrics.get("ok"):
            return ""
        lines = []
        for line in lyrics.get("lines", [])[:750]:
            start, end = float(line["t"]), float(line["e"])
            if not (math.isfinite(start) and math.isfinite(end) and start <= end):
                continue
            words = "".join(str(word.get("x", "")) for word in line.get("w", []))
            lines.append([round(start, 3), round(end, 3), words.strip()[:360]])
        if not lines:
            return ""
        return sorted(lines)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


class WidgetService:
    def __init__(self):
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.introspection = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        self.bus.register_object(OBJECT, self.introspection.interfaces[0], self.method, self.property, None)
        self.owner = Gio.bus_own_name_on_connection(self.bus, SERVICE, Gio.BusNameOwnerFlags.NONE, None, None)
        self.watch = 0
        self.capture = None
        self.cava = None
        self.buff = b""
        self.stream = None
        self.last_update = time.monotonic()
        self.pid = 0
        self.app = ""
        self.metadata = {}
        self.lrclib = {}
        self.covers = {}
        self.loading_track = ""
        self.pending = False
        self.values = {
            "Bands": GLib.Variant("ai", SILENCE),
            "SpectrumActive": GLib.Variant("b", False),
            "Lyrics": GLib.Variant("s", ""),
            "LyricsState": GLib.Variant("s", ""),
            "Cover": GLib.Variant("s", ""),
        }
        self.runtime = tempfile.TemporaryDirectory(prefix="niebla-media-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        self.fifo = Path(self.runtime.name) / "audio.pcm"
        os.mkfifo(self.fifo, 0o600)
        self.config = self.fifo.with_name("cava.conf")
        self.config.write_text(f"""[general]
framerate = 20
bars = {BANDS}
[input]
method = fifo
source = {self.fifo}
sample_rate = 44100
sample_bits = 16
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 100
channels = mono
""")
        GLib.timeout_add_seconds(1, self.expire)
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.quit)

    def method(self, _connection, _sender, _path, _interface, name, parameters, reply):
        if name == "Tick":
            target = parameters.unpack()[0]
            self.app = target if target in SPOTIFY else ""
            self.pid = int(target) if re.fullmatch(r"[1-9]\d{0,9}", target) else 0
            self.last_update = time.monotonic()
            if not self.pending:
                self.pending = True
                GLib.idle_add(self.refresh)
        elif name == "Release":
            GLib.idle_add(self.quit)
        elif name == "FindLyrics":
            self.find_lyrics()
        reply.return_value(None)

    def property(self, _connection, _sender, _path, _interface, name):
        return self.values[name]

    def publish(self, **values):
        changed = {key: value for key, value in values.items() if not self.values[key].equal(value)}
        if not changed:
            return
        self.values.update(changed)
        self.bus.emit_signal(None, OBJECT, PROPERTIES, "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", (SERVICE, changed, [])))

    def refresh(self):
        self.pending = False
        self.metadata = self.spotify_metadata() if self.app else {}
        stream = audio_stream(self.pid)
        if stream != self.stream:
            self.stop_spectrum()
            if stream and CAVA:
                self.start_spectrum(stream)
        self.publish_lyrics()
        self.refresh_cover()
        return GLib.SOURCE_REMOVE

    def spotify_metadata(self):
        service = SPOTIFY[self.app]
        try:
            self.pid = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                       "GetConnectionUnixProcessID", GLib.Variant("(s)", (service,)), None,
                                       Gio.DBusCallFlags.NO_AUTO_START, 350, None).unpack()[0]
            return self.bus.call_sync(service, PLAYER_OBJECT, PROPERTIES, "Get",
                                          GLib.Variant("(ss)", (PLAYER, "Metadata")), None,
                                          Gio.DBusCallFlags.NO_AUTO_START, 400, None).unpack()[0]
        except GLib.Error:
            return {}

    @staticmethod
    def track_id(metadata):
        match = re.fullmatch(r"https://open\.spotify\.com/track/([A-Za-z0-9]{22})", metadata.get("xesam:url", ""))
        return match[1] if match else ""

    def publish_lyrics(self):
        identity = self.track_id(self.metadata)
        lines = (read_lyrics(identity) if self.app == "materialfy" else None) or self.lrclib.get(identity)
        payload = {"title": self.metadata.get("xesam:title", ""), "album": self.metadata.get("xesam:album", ""),
                   "lines": lines}
        state = "loading" if identity and identity == self.loading_track else ""
        if identity and identity in self.lrclib and not lines:
            state = "unavailable"
        self.publish(Lyrics=GLib.Variant("s", json.dumps(payload, ensure_ascii=False) if lines else ""),
                     LyricsState=GLib.Variant("s", state))

    def find_lyrics(self):
        if not self.app:
            return
        self.metadata = self.spotify_metadata()
        identity = self.track_id(self.metadata)
        artists = self.metadata.get("xesam:artist", [])
        title = self.metadata.get("xesam:title", "")
        if not identity or not artists or not title or self.loading_track:
            return
        signature = {
            "track_name": title[:256], "artist_name": artists[0][:200],
            "album_name": self.metadata.get("xesam:album", "")[:220],
        }
        duration = round(self.metadata.get("mpris:length", 0) / 1_000_000)
        if 0 < duration <= 3600:
            signature["duration"] = duration
        query = urlencode(signature)
        self.loading_track = identity
        self.publish_lyrics()
        thread = threading.Thread(target=self.lyrics_request, args=(identity, query), daemon=True)
        thread.start()

    def lyrics_request(self, identity, query):
        lines = []
        try:
            request = Request("https://lrclib.net/api/get-cached?" + query,
                              headers={"User-Agent": "Niebla-Plasma/3.0 (local desktop widget)"})
            with urlopen(request, timeout=5) as response:
                payload = json.loads(response.read(500_000))
            sync = payload.get("syncedLyrics") or ""
            time_tag = re.compile(r"\[(\d{1,3}):(\d{2}(?:\.\d{1,3})?)\]")
            timed = []
            for line in sync.splitlines()[:750]:
                text = time_tag.sub("", line).strip()[:360]
                for minute, second in time_tag.findall(line):
                    timed.append((round(int(minute) * 60 + float(second), 3), text))
            timed.sort()
            for index, (start, text) in enumerate(timed):
                end = timed[index + 1][0] if index + 1 < len(timed) else start + 5
                lines.append([start, end, text])
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        GLib.idle_add(self.finish_lyrics, identity, lines)

    def finish_lyrics(self, identity, lines):
        self.loading_track = ""
        self.lrclib[identity] = lines
        self.publish_lyrics()
        return GLib.SOURCE_REMOVE

    def refresh_cover(self):
        url = self.metadata.get("mpris:artUrl", "")
        if not re.fullmatch(r"https://i\.scdn\.co/image/[A-Za-z0-9]+", url):
            self.publish(Cover=GLib.Variant("s", ""))
            return
        if url not in self.covers:
            self.covers[url] = ""
            threading.Thread(target=self.cover_request, args=(url,), daemon=True).start()
        local = self.covers[url]
        self.publish(Cover=GLib.Variant("s", json.dumps({"url": url, "local": local}) if local else ""))

    def cover_request(self, url):
        try:
            with urlopen(url, timeout=4) as response:
                if not re.fullmatch(r"https://i\.scdn\.co/image/[A-Za-z0-9]+", response.geturl()):
                    return
                data = response.read(1_500_001)
            if len(data) > 1_500_000 or not data.startswith(b"\xff\xd8\xff"):
                return
            path = Path(self.runtime.name) / (url.rsplit("/", 1)[1] + ".jpg")
            path.write_bytes(data)
        except OSError:
            return
        GLib.idle_add(self.finish_cover, url, path.as_uri())

    def finish_cover(self, url, local):
        self.covers[url] = local
        self.refresh_cover()
        return GLib.SOURCE_REMOVE

    def start_spectrum(self, stream):
        try:
            self.cava = subprocess.Popen([CAVA, "-p", str(self.config)], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            with os.fdopen(os.open(self.fifo, os.O_RDWR | os.O_CLOEXEC), "wb") as fifo:
                self.capture = subprocess.Popen(
                    ["/usr/bin/pw-record", f"--target={stream}", "--rate=44100",
                     "--channels=2", "--format=s16", "--raw",
                     "--properties", json.dumps({
                         "node.passive": True, "node.dont-fallback": True,
                         "node.dont-reconnect": True, "application.name": "Niebla",
                     }),
                     "-"],
                    stdout=fifo, stderr=subprocess.DEVNULL)
            fd = self.cava.stdout.fileno()
            os.set_blocking(fd, False)
            self.watch = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, fd,
                                              GLib.IOCondition.IN | GLib.IOCondition.HUP, self.on_data)
            self.stream = stream
        except OSError:
            self.stop_spectrum()

    def on_data(self, fd, condition):
        try:
            chunk = os.read(fd, 4096)
        except BlockingIOError:
            return GLib.SOURCE_CONTINUE
        if not chunk or condition & GLib.IOCondition.HUP:
            self.watch = 0
            self.stop_spectrum()
            return GLib.SOURCE_REMOVE
        self.buff += chunk
        if b"\n" not in self.buff:
            self.buff = self.buff[-4096:]
            return GLib.SOURCE_CONTINUE
        *lines, self.buff = self.buff.split(b"\n")
        match = re.fullmatch(rb"(?:\d{1,3};){14}", lines[-1].strip())
        if match:
            values = [min(100, int(part)) for part in match[0].split(b";")[:-1]]
            self.publish(Bands=GLib.Variant("ai", values), SpectrumActive=GLib.Variant("b", True))
        return GLib.SOURCE_CONTINUE

    def stop_spectrum(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = 0
        for child in (self.capture, self.cava):
            if child is not None:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=.25)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                if child.stdout:
                    child.stdout.close()
        self.capture = self.cava = self.stream = None
        self.buff = b""
        self.publish(Bands=GLib.Variant("ai", SILENCE), SpectrumActive=GLib.Variant("b", False))

    def expire(self):
        if time.monotonic() - self.last_update > 6:
            return self.quit()
        return GLib.SOURCE_CONTINUE

    def quit(self):
        self.stop_spectrum()
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self):
        try:
            self.loop.run()
        finally:
            self.stop_spectrum()
            self.runtime.cleanup()
            Gio.bus_unown_name(self.owner)


if __name__ == "__main__":
    WidgetService().run()
