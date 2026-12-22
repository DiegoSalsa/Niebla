#!/usr/bin/python3
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
from threading import Thread

import niebla_features as features
from niebla_codex import CodexActivity

from gi.repository import Gio, GLib

NAME = "org.niebla.Sistema"
PATH = "/org/niebla/Sistema"
PROP = "org.freedesktop.DBus.Properties"
NM = ("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager")
BT = ("org.bluez", "/org/bluez/hci0", "org.bluez.Adapter1")
POWER = ("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles", "org.freedesktop.UPower.PowerProfiles")
BAT = ("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device")
UP = ("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower")
BR = ("org.kde.ScreenBrightness", "/org/kde/ScreenBrightness/display0", "org.kde.ScreenBrightness.Display")
NIGHT = ("org.kde.KWin.NightLight", "/org/kde/KWin/NightLight", "org.kde.KWin.NightLight")
VOLUME = "@DEFAULT_AUDIO_SINK@"
UPOWER_TYPE_BATTERY = 2
XML = """
<node><interface name="org.niebla.Sistema">
<method name="Lease"/>
<method name="IslandLease"/>
<method name="Weather"/>
<method name="Tint"><arg type="s" direction="in"/></method>
<method name="Projects"/>
<method name="Job"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
<method name="Apply"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
<method name="Event"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
<method name="Timer"><arg type="s" direction="in"/></method>
<property name="State" type="s" access="read"/>
<property name="Activity" type="s" access="read"/>
<property name="Forecast" type="s" access="read"/>
<property name="ProjectsState" type="s" access="read"/>
<property name="Build" type="s" access="read"/>
<property name="Codex" type="s" access="read"/>
<property name="Ambient" type="s" access="read"/>
</interface></node>
"""


def shell(*argv, timeout=2):
    return subprocess.check_output(argv, text=True, timeout=timeout, stderr=subprocess.DEVNULL).strip()


class Bridge:
    def __init__(self):
        self.user = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.loop = GLib.MainLoop()
        self.introspection = Gio.DBusNodeInfo.new_for_xml(XML)
        self.user.register_object(PATH, self.introspection.interfaces[0], self.dispatch, self.property, None)
        self.owner = Gio.bus_own_name_on_connection(self.user, NAME, Gio.BusNameOwnerFlags.NONE, None, None)
        self.value = dict.fromkeys(("State", "Activity", "Forecast", "ProjectsState", "Build", "Codex", "Ambient"), "{}")
        self.jobs = {}
        self.codex = CodexActivity()
        self.codex_due = self.island_lease = 0
        self.refreshing = set()
        self.weather_key = None
        self.weather_due = 0
        self.projects_due = 0
        self.state = {}
        self.last_lease = time.monotonic()
        self.timer_end = 0
        self.pending = 0
        self.pa = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        os.set_blocking(self.pa.stdout.fileno(), False)
        self.pulse_watch = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self.pa.stdout.fileno(),
                                                GLib.IOCondition.IN | GLib.IOCondition.HUP, self.pulse)
        for endpoint in (NM, BT, POWER, BAT, UP):
            self.system.signal_subscribe(endpoint[0], PROP, "PropertiesChanged", endpoint[1], None,
                                         Gio.DBusSignalFlags.NONE, self.system_changed)
        for endpoint in (BR, NIGHT):
            self.user.signal_subscribe(endpoint[0], PROP, "PropertiesChanged", endpoint[1], None,
                                       Gio.DBusSignalFlags.NONE, self.system_changed)
        self.user.signal_subscribe(NIGHT[0], NIGHT[2], None, NIGHT[1], None,
                                   Gio.DBusSignalFlags.NONE, self.system_changed)
        try:
            directory = Gio.File.new_for_path(shell("xdg-user-dir", "DOWNLOAD"))
            self.downloads = directory.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.downloads.connect("changed", self.download_changed)
            self.partial = {}
        except (GLib.Error, OSError, subprocess.SubprocessError):
            self.downloads = None

        GLib.timeout_add_seconds(1, self.tick)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.quit)
        self.refresh()

    def get_all(self, bus, endpoint):
        service, path, iface = endpoint
        try:
            return bus.call_sync(service, path, PROP, "GetAll", GLib.Variant("(s)", (iface,)),
                                 None, Gio.DBusCallFlags.NONE, 750, None).unpack()[0]
        except GLib.Error:
            return {}

    def set(self, bus, endpoint, name, value):
        service, path, iface = endpoint
        bus.call_sync(service, path, PROP, "Set", GLib.Variant("(ssv)", (iface, name, value)),
                      None, Gio.DBusCallFlags.NONE, 2500, None)

    def property(self, bus, sender, path, iface, name):
        return GLib.Variant("s", self.value[name])

    def publish(self, key, data):
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        if encoded != self.value[key]:
            self.value[key] = encoded
            self.user.emit_signal(None, PATH, PROP, "PropertiesChanged",
                                  GLib.Variant("(sa{sv}as)", (NAME, {key: GLib.Variant("s", encoded)}, [])))

    def report(self, title, detail, kind="info"):
        self.publish("Activity", {"title": title[:104], "detail": detail[:180],
                                  "kind": kind, "stamp": time.time_ns() // 1000000})

    def dispatch(self, bus, sender, path, iface, name, parameters, reply):
        args = parameters.unpack()
        if name == "Lease":
            self.last_lease = time.monotonic()
        elif name == "IslandLease":
            self.last_lease = self.island_lease = time.monotonic()
            self.scan_codex(self.island_lease)
        elif name == "Tint":
            if args[0] in {"dawn", "day", "dusk", "night"}:
                self.publish("Ambient", {"phase": args[0]})
        elif name == "Weather":
            self.last_lease = time.monotonic()
            self.request_weather()
        elif name == "Projects":
            self.last_lease = time.monotonic()
            if time.monotonic() >= self.projects_due:
                self.projects_due = time.monotonic() + 4
                self.fetch("ProjectsState", features.projects)
        elif name == "Job":
            self.update_job(*args)
        elif name == "Apply":
            GLib.idle_add(self.apply, *args)
        elif name == "Event":
            self.report(*args, kind="development")
        elif name == "Timer":
            if args[0] in ("0", "5", "15", "25"):
                self.timer_end = int(time.time()) + 60 * int(args[0]) if args[0] != "0" else 0
                self.queue()
                self.report("Temporizador" if self.timer_end else "Temporizador cancelado",
                            f"{args[0]} minutos" if self.timer_end else "", "timer")
        reply.return_value(None)

    def fetch(self, key, read, finished=None):
        if key in self.refreshing:
            return
        self.refreshing.add(key)

        def complete(data):
            self.refreshing.discard(key)
            if finished:
                finished(data)
            else:
                self.publish(key, data)
            return GLib.SOURCE_REMOVE

        def worker():
            try:
                data = read()
            except (OSError, ValueError, TypeError, RuntimeError):
                data = {}
            GLib.idle_add(complete, data)

        Thread(target=worker, daemon=True).start()

    def request_weather(self):
        settings = features.weather_settings()
        if settings != self.weather_key:
            self.weather_key = settings
            self.weather_due = 0
            self.publish("Forecast", {"status": "loading" if settings else "disabled"})
        if not settings:
            self.publish("Forecast", {"status": "disabled"})
        elif time.monotonic() >= self.weather_due:
            if "Forecast" in self.refreshing:
                return
            self.weather_due = time.monotonic() + 1800

            def finished(data):
                if settings != self.weather_key:
                    return
                if data.get("status") == "ready":
                    self.publish("Forecast", data)
                else:
                    cached = json.loads(self.value["Forecast"])
                    if time.time() - cached.get("stamp", 0) < 5400:
                        self.publish("Forecast", cached | {"stale": True})
                    else:
                        self.publish("Forecast", data or {"status": "offline"})
                    self.weather_due = time.monotonic() + 300

            self.fetch("Forecast", lambda: features.forecast(settings), finished)

    def update_job(self, action, pid, label, value):
        if not pid.isdecimal() or len(pid) > 10:
            return
        if action == "start":
            started = features.process_start(pid)
            if not started or len(self.jobs) >= 24:
                return
            self.jobs[pid] = {"title": label[:104], "percent": -1, "identity": started}
        elif action == "progress" and pid in self.jobs and value.isdecimal():
            self.jobs[pid]["percent"] = min(100, int(value))
        elif action == "finish":
            self.jobs.pop(pid, None)
        self.publish_build()

    def publish_build(self):
        latest = next(reversed(self.jobs.values()), {})
        items = [{"title": job["title"], "percent": job["percent"]} for job in reversed(self.jobs.values())]
        self.publish("Build", latest | {"count": len(items), "items": items})

    def scan_codex(self, now):
        if now >= self.codex_due:
            self.codex_due = now + 2
            self.fetch("Codex", self.codex.read)

    def apply(self, name, value):
        try:
            if name == "wifi" and value in ("0", "1"):
                self.set(self.system, NM, "WirelessEnabled", GLib.Variant("b", value == "1"))
            elif name == "bluetooth" and value in ("0", "1"):
                self.set(self.system, BT, "Powered", GLib.Variant("b", value == "1"))
            elif name == "profile" and value in self.state.get("profiles", []):
                self.set(self.system, POWER, "ActiveProfile", GLib.Variant("s", value))
            elif name == "mute" and value in ("0", "1"):
                shell("wpctl", "set-mute", VOLUME, value)
            elif name == "volume" and value.isdigit() and 0 <= int(value) <= 100:
                shell("wpctl", "set-volume", "-l", "1.0", VOLUME, value + "%")
            elif name == "brightness" and value.isdigit() and 1 <= int(value) <= 100:
                level = round(self.state["maxLight"] * int(value) / 100)
                self.user.call_sync(BR[0], BR[1], BR[2], "SetBrightness", GLib.Variant("(iu)", (level, 0)),
                                    None, Gio.DBusCallFlags.NONE, 2000, None)
            elif name == "night" and value in ("0", "1"):
                shell("kwriteconfig6", "--notify", "--file", "kwinrc", "--group", "NightColor", "--key", "Active",
                      "true" if value == "1" else "false")
                self.user.call_sync("org.kde.KWin", "/KWin", "org.kde.KWin", "reconfigure", None,
                                    None, Gio.DBusCallFlags.NONE, 2000, None)
            self.queue()
        except (OSError, subprocess.SubprocessError, GLib.Error, TypeError, KeyError) as error:
            self.report("Control no disponible", str(error).splitlines()[0], "error")
            self.queue()
        return GLib.SOURCE_REMOVE

    def refresh(self):
        self.pending = 0
        nm = self.get_all(self.system, NM)
        bt = self.get_all(self.system, BT)
        bat = self.get_all(self.system, BAT)
        up = self.get_all(self.system, UP)
        ps = self.get_all(self.system, POWER)
        br = self.get_all(self.user, BR)
        nl = self.get_all(self.user, NIGHT)
        try:
            audio = shell("wpctl", "get-volume", VOLUME)
            volume = float(audio.split()[1]) * 100
            mute = "MUTED" in audio
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            volume, mute = None, False
        has_battery = bat.get("IsPresent") is True and bat.get("Type") == UPOWER_TYPE_BATTERY
        percentage = bat.get("Percentage") if has_battery else None
        max_light = br.get("MaxBrightness") or 1
        state = {
            "wifi": nm.get("WirelessEnabled"), "bluetooth": bt.get("Powered"),
            "volume": round(volume) if volume is not None else None, "muted": mute,
            "light": round(br["Brightness"] * 100 / max_light) if "Brightness" in br else None,
            "maxLight": max_light, "hasBattery": has_battery,
            "battery": round(percentage) if percentage is not None else None,
            "onBattery": up.get("OnBattery") if has_battery else None,
            "charging": has_battery and bat.get("State") == 1,
            "night": nl.get("enabled"), "nightRunning": nl.get("running"),
            "profiles": [profile.get("Profile") for profile in ps.get("Profiles", [])],
            "profile": ps.get("ActiveProfile"), "timerEnd": self.timer_end
        }
        if self.state:
            previous_on_battery = self.state.get("onBattery")
            if previous_on_battery is not None and state["onBattery"] is not None and state["onBattery"] != previous_on_battery:
                detail = f"{state['battery']} % de batería" if state["battery"] is not None else ""
                self.report("Cargador desconectado" if state["onBattery"] else "Cargador conectado", detail, "power")
            elif state["light"] is not None and state["light"] != self.state.get("light"):
                self.report("Brillo", f"{state['light']} %", "brightness")
            elif state["volume"] is not None and (state["volume"], state["muted"]) != (self.state.get("volume"), self.state.get("muted")):
                self.report("Volumen", "Silenciado" if mute else f"{volume:.0f} %", "volume")
            elif state["battery"] is not None and state["battery"] in (20, 10) and state["battery"] != self.state.get("battery"):
                self.report("Batería baja", f"{state['battery']} %", "power")
        self.state = state
        self.publish("State", state)
        return GLib.SOURCE_REMOVE

    def queue(self):
        if not self.pending:
            self.pending = GLib.timeout_add(130, self.refresh)

    def system_changed(self, *unused):
        self.queue()

    def pulse(self, fd, condition):
        if condition & GLib.IOCondition.HUP:
            return GLib.SOURCE_REMOVE
        try:
            changes = os.read(fd, 8192)
        except BlockingIOError:
            return GLib.SOURCE_CONTINUE
        if b"sink #" in changes or b"on server" in changes:
            self.queue()
        return GLib.SOURCE_CONTINUE

    def download_changed(self, _monitor, file, other, event):
        def partial(name):
            return name.endswith((".part", ".crdownload", ".download"))

        name = file.get_basename() or ""
        destination = other.get_basename() if other else ""
        if event in (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.MOVED_IN) and partial(name):
            if name not in self.partial:
                self.partial[name] = time.monotonic()
                self.report("Descarga en curso", name.rsplit(".", 1)[0], "download")
        elif event in (Gio.FileMonitorEvent.RENAMED, Gio.FileMonitorEvent.MOVED):
            if partial(name) and destination and not partial(destination):
                self.partial.pop(name, None)
                self.report("Descarga terminada", destination, "download")
        elif event == Gio.FileMonitorEvent.DELETED:
            self.partial.pop(name, None)

    def tick(self):
        if self.timer_end and time.time() >= self.timer_end:
            self.timer_end = 0
            self.report("Tiempo cumplido", "Terminó el temporizador de Niebla", "timer")
            subprocess.Popen(["notify-send", "-a", "Niebla", "Tiempo cumplido", "Terminó el temporizador"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.queue()
        stale = [pid for pid, job in self.jobs.items() if features.process_start(pid) != job["identity"]]
        for pid in stale:
            self.jobs.pop(pid, None)
        if stale:
            self.publish_build()
        now = time.monotonic()
        if self.island_lease and now - self.island_lease < 18:
            self.scan_codex(now)
        elif "Codex" not in self.refreshing:
            self.publish("Codex", {"items": []})
        if now - self.last_lease > 24 and not (self.timer_end or self.jobs or self.refreshing):
            return self.quit()
        return GLib.SOURCE_CONTINUE

    def quit(self):
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self):
        try:
            self.loop.run()
        finally:
            if self.pa.poll() is None:
                self.pa.terminate()
                self.pa.wait(timeout=2)
            Gio.bus_unown_name(self.owner)


if __name__ == "__main__":
    Bridge().run()
