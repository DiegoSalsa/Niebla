# SPDX-License-Identifier: MIT
"""Explicitly selected Niebla settings and bidirectional, optimistic synchronization."""
from hashlib import sha256
import json
import subprocess
from threading import RLock

import niebla_core as core
import niebla_link_transport as net

CATEGORIES = ("profiles", "active", "wallpaper", "modules", "weather")
SCHEDULES = ("solar", "clock", "dawn", "day", "dusk", "night")
SPEEDS = ("0.5", "0.85", "0.9", "1.0", "1.05", "1.25")
MODULES = ("island", "media", "control", "gesture", "tiling", "blur")
WALLPAPER_KEYS = {"battery": "PauseOnBattery", "cover": "PauseWhenCovered", "schedule": "Schedule"}


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def decision(local, remote, base):
    if local == remote:
        return "same"
    if base == remote:
        return "push"
    if base == local:
        return "pull"
    return "conflict"


def selection(value):
    if not isinstance(value, list) or any(not isinstance(item, str) or item not in CATEGORIES for item in value):
        raise ValueError("Categorías de configuración inválidas.")
    return [category for category in CATEGORIES if category in value]


def validate(category, value):
    if category == "active":
        if isinstance(value, str) and value in core.PROFILES:
            return value
    elif category == "profiles" and isinstance(value, dict) and value.keys() == core.PROFILES.keys():
        result = {}
        for key, default in core.PROFILES.items():
            fields = value[key]
            if not isinstance(fields, dict) or fields.keys() != default.keys() or fields["name"] != default["name"]:
                break
            if (any(type(fields[field]) is not bool for field, item in default.items() if type(item) is bool)
                    or fields["speed"] not in SPEEDS or fields["schedule"] not in SCHEDULES
                    or fields["energy"] not in ("balanced", "power-saver", "performance")):
                break
            result[key] = fields.copy()
        if len(result) == len(core.PROFILES):
            return result
    elif category == "wallpaper" and isinstance(value, dict) and value.keys() == {"battery", "cover", "schedule", "speed"}:
        if (type(value["battery"]) is bool and type(value["cover"]) is bool
                and value["schedule"] in SCHEDULES and value["speed"] in SPEEDS):
            return value.copy()
    elif category == "modules" and isinstance(value, dict) and value.keys() == set(MODULES):
        if all(type(item) is bool for item in value.values()):
            return value.copy()
    elif category == "weather" and isinstance(value, dict) and value.keys() == {"enabled", "city", "latitude", "longitude"}:
        if (type(value["enabled"]) is bool and isinstance(value["city"], str) and len(value["city"]) <= 100
                and all(char.isprintable() for char in value["city"])
                and type(value["latitude"]) in (float, int) and type(value["longitude"]) in (float, int)
                and -90 <= value["latitude"] <= 90 and -180 <= value["longitude"] <= 180):
            return {**value, "latitude": float(value["latitude"]), "longitude": float(value["longitude"])}
    raise ValueError("Configuración de Niebla inválida.")


class DesktopSettings:
    """Translate portable values through the same interfaces as Niebla Settings."""
    def read(self, category):
        if category == "profiles":
            value = {key: {field: fields[field] for field in core.PROFILES[key]}
                     for key, fields in core.profiles().items()}
        elif category == "active":
            value = core.current_profile()
        elif category == "weather":
            value = core.read_json(core.NIEBLA / "weather.json", {})
            defaults = {"enabled": False, "city": "", "latitude": 0.0, "longitude": 0.0}
            value = {key: value.get(key, default) for key, default in defaults.items()}
        elif category == "wallpaper":
            result = core.plasma("const d=desktops().find(x=>x.screen===0);print(d?.id);")
            desk = result[0] if isinstance(result, list) else result
            if not str(desk).isdecimal():
                raise ValueError("Escritorio principal no encontrado.")
            path = "plasma-org.kde.plasma.desktop-appletsrc"
            args = ("kreadconfig6", "--file", path, "--group", "Containments", "--group", str(desk),
                    "--group", "Wallpaper", "--group", "local.niebla.horas", "--group", "General")
            value = {key: core.command(*args, "--key", field, "--default", "solar" if key == "schedule" else "true")
                     for key, field in WALLPAPER_KEYS.items()}
            for key in ("battery", "cover"):
                value[key] = value[key] == "true"
            value["speed"] = core.read("kdeglobals", "KDE", "AnimationDurationFactor", "1.0")
            value["speed"] = next((speed for speed in SPEEDS if float(speed) == float(value["speed"])), "1.0")
        elif category == "modules":
            result = core.plasma("""
                const p=(align)=>panels().find(w=>w.location==='top'&&w.alignment===align);
                const widget=(area,id)=>area?.widgets().find(w=>w.type===id);
                function enabled(w,key){if(!w)return false;w.currentConfigGroup=['General'];return w.readConfig(key,true);}
                print(JSON.stringify({island:enabled(widget(p('center'),'local.niebla.isla'),'ActivitiesEnabled'),
                    media:enabled(widget(desktops().find(d=>d.screen===0),'local.niebla.media'),'Enabled'),
                    control:!!widget(p('right'),'local.niebla.control')}));
            """)
            value = json.loads(result[0] if isinstance(result, list) else result)
            value.update(gesture=core.read("kwinrc", "Plugins", "niebla-gestoEnabled", "true") == "true",
                         tiling=core.read("kwinrc", "Script-niebla-auto", "StartTiled", "false") == "true",
                         blur=core.read("kwinrc", "Plugins", "blurEnabled", "true") == "true")
        else:
            raise ValueError("Categoría desconocida.")
        return validate(category, value)

    def write(self, category, value):
        value = validate(category, value)
        if category == "profiles":
            core.write_json(core.NIEBLA / "profiles.json", value)
        elif category == "active":
            core.use_profile(value)
        elif category == "weather":
            current = core.read_json(core.NIEBLA / "weather.json", {})
            core.write_json(core.NIEBLA / "weather.json", current | value)
        elif category == "wallpaper":
            current = self.read(category)
            for key in WALLPAPER_KEYS:
                if current[key] != value[key]:
                    core.wallpaper(key, value[key])
            if current["speed"] != value["speed"]:
                core.write("kdeglobals", "KDE", "AnimationDurationFactor", value["speed"])
                core.kwin("reconfigure")
        elif category == "modules":
            current = self.read(category)
            for key in MODULES:
                if current[key] != value[key]:
                    core.change_module(key, value[key])


class SettingsSync:
    def __init__(self, directory, backend=None):
        self.path = directory / "settings-baselines.json"
        self.baselines = core.read_json(self.path, {})
        self.backend = backend or DesktopSettings()
        self.lock = RLock()
        self.conflicts = {}

    def snapshot(self, categories):
        with self.lock:
            values = {}
            for category in selection(categories):
                try:
                    values[category] = self.backend.read(category)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    continue
            return values

    def remember(self, peer, category, value):
        updated = self.baselines | {peer: self.baselines.get(peer, {}) | {category: fingerprint(value)}}
        core.write_json(self.path, updated)
        self.baselines = updated
        self.conflicts.get(peer, {}).pop(category, None)

    def apply(self, peer, category, expected, value, authorize):
        value = validate(category, value)
        with self.lock:
            authorize()
            current = self.backend.read(category)
            if fingerprint(current) != expected:
                raise net.Rejected(409, "La configuración cambió durante la sincronización.")
            if current != value:
                try:
                    self.backend.write(category, value)
                    if self.backend.read(category) != value:
                        raise ValueError("El equipo no pudo aplicar la configuración completa.")
                    authorize()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    self.backend.write(category, current)
                    raise
            self.remember(peer, category, value)

    def synchronize(self, peer, categories, request, authorize, resolution=None):
        categories = selection(categories)
        remote = request("GET", "/v1/settings").get("values", {})
        if not isinstance(remote, dict):
            raise ValueError("Configuración remota inválida.")
        if categories and not set(categories) & remote.keys():
            raise net.Rejected(403, "El otro equipo no ha compartido ninguna de las categorías seleccionadas.")
        changed = 0
        for category in categories:
            authorize()
            if category not in remote:
                continue
            other = validate(category, remote[category])
            with self.lock:
                here = self.backend.read(category)
                local_hash, remote_hash = fingerprint(here), fingerprint(other)
                base = self.baselines.get(peer, {}).get(category)
                action = decision(local_hash, remote_hash, base)
                previous = self.conflicts.get(peer, {}).get(category)
                if resolution is not None:
                    if category != resolution["category"]:
                        continue
                    if previous != {"local": here, "remote": other} or previous != {
                            "local": resolution["local"], "remote": resolution["remote"]}:
                        action = "conflict"
                    else:
                        action = "push" if resolution["choice"] == "local" else "pull"
                if action == "conflict":
                    self.conflicts.setdefault(peer, {})[category] = {"local": here, "remote": other}
                    continue
            if action == "same" and base == local_hash:
                continue
            value = here if action in ("push", "same") else other
            request("POST", "/v1/settings", {"category": category, "expected": remote_hash, "value": value})
            if action == "pull":
                self.apply(peer, category, local_hash, value, authorize)
            else:
                with self.lock:
                    authorize()
                    self.remember(peer, category, value)
            changed += action != "same"
        return changed

    def forget(self, peer):
        with self.lock:
            self.conflicts.pop(peer, None)
            if peer in self.baselines:
                updated = dict(self.baselines)
                del updated[peer]
                core.write_json(self.path, updated)
                self.baselines = updated

    def view(self):
        with self.lock:
            return {peer: dict(values) for peer, values in self.conflicts.items()}
