# SPDX-License-Identifier: MIT
"""Explicitly selected Niebla settings and bidirectional, optimistic synchronization."""
from hashlib import sha256
import json
import re
import subprocess
from threading import RLock

import niebla_core as core
import niebla_link_sync_state as sync_state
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
    def __init__(self, directory, backend=None, peers=None):
        self.path = directory / "settings-baselines.json"
        self.backend = backend or DesktopSettings()
        self.lock = RLock()
        baselines, conflicts = sync_state.load(self.path)
        self.baselines = {}
        self.conflicts = {}
        for peer in baselines.keys() | conflicts.keys():
            if not net.DEVICE.fullmatch(peer) or (peers is not None and peer not in peers):
                continue
            records = baselines.get(peer, {})
            if isinstance(records, dict):
                values = {category: digest for category, digest in records.items()
                          if category in CATEGORIES and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)}
                if values:
                    self.baselines[peer] = values
            records = conflicts.get(peer, {})
            if not isinstance(records, dict):
                continue
            for category, value in records.items():
                try:
                    if category not in CATEGORIES or not isinstance(value, dict) or value.keys() != {"local", "remote"}:
                        continue
                    current = {side: validate(category, value[side]) for side in ("local", "remote")}
                except (ValueError, TypeError):
                    continue
                self.conflicts.setdefault(peer, {})[category] = current
        if baselines != self.baselines or conflicts != self.conflicts:
            sync_state.save(self.path, self.baselines, self.conflicts)

    def store(self, baselines, conflicts):
        if baselines != self.baselines or conflicts != self.conflicts:
            sync_state.save(self.path, baselines, conflicts)
            self.baselines, self.conflicts = baselines, conflicts

    def snapshot(self, categories):
        with self.lock:
            values = {}
            for category in selection(categories):
                try:
                    values[category] = validate(category, self.backend.read(category))
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    continue
            return values

    def remember(self, peer, category, value):
        updated = self.baselines | {peer: self.baselines.get(peer, {}) | {category: fingerprint(value)}}
        pending = {key: entry for key, entry in self.conflicts.get(peer, {}).items() if key != category}
        self.store(updated, sync_state.replace(self.conflicts, peer, pending))

    def record_conflict(self, peer, category, values):
        pending = self.conflicts.get(peer, {}) | {category: values}
        self.store(self.baselines, self.conflicts | {peer: pending})

    def apply(self, peer, category, expected, value, authorize, resolving=False, check=False, source=None):
        value = validate(category, value)
        with self.lock:
            authorize()
            current = validate(category, self.backend.read(category))
            if fingerprint(current) != expected:
                raise net.Rejected(409, "La configuración cambió durante la sincronización.")
            if category in self.conflicts.get(peer, {}) and not resolving and (current != value or source != expected):
                if current != value:
                    self.record_conflict(peer, category, {"local": current, "remote": value})
                raise net.Rejected(409, "La categoría tiene un conflicto pendiente de resolución.")
            if check:
                if current != value:
                    raise net.Rejected(409, "La comprobación no coincide con el valor vigente.")
                return
            if current != value:
                try:
                    self.backend.write(category, value)
                    if validate(category, self.backend.read(category)) != value:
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
            if category not in remote or (resolution is not None and category != resolution["category"]):
                continue
            other = validate(category, remote[category])
            with self.lock:
                here = validate(category, self.backend.read(category))
                local_hash, remote_hash = fingerprint(here), fingerprint(other)
                base = self.baselines.get(peer, {}).get(category)
                action = decision(local_hash, remote_hash, base)
                previous = self.conflicts.get(peer, {}).get(category)
                if here != other:
                    if resolution is not None:
                        if previous != {"local": here, "remote": other} or previous != {
                                "local": resolution["local"], "remote": resolution["remote"]}:
                            action = "conflict"
                        else:
                            action = "push" if resolution["choice"] == "local" else "pull"
                    elif previous is not None:
                        # A pending difference remains a conflict even when one
                        # side returns to the last synchronized value.
                        action = "conflict"
                authorize()
                if action == "conflict":
                    self.record_conflict(peer, category, {"local": here, "remote": other})
                    continue
                if action == "same" and base == local_hash and previous is None:
                    continue
            value = here if action in ("push", "same") else other
            data = {"category": category, "expected": remote_hash, "value": value, "resolve": resolution is not None,
                    "source": local_hash}
            try:
                if action == "pull":
                    # Verify the source before applying and acknowledge it only
                    # after the local change succeeds.
                    request("POST", "/v1/settings", data | {"check": True})
                    self.apply(peer, category, local_hash, value, authorize, resolving=resolution is not None)
                    request("POST", "/v1/settings", data | {"source": remote_hash})
                else:
                    request("POST", "/v1/settings", data)
                    with self.lock:
                        authorize()
                        self.remember(peer, category, value)
            except net.Rejected as error:
                if error.code != 409:
                    raise
                with self.lock:
                    authorize()
                    latest = validate(category, self.backend.read(category))
                    self.record_conflict(peer, category, {"local": latest, "remote": other})
                continue
            changed += action != "same"
        return changed

    def forget(self, peer):
        with self.lock:
            self.store(sync_state.replace(self.baselines, peer, {}), sync_state.replace(self.conflicts, peer, {}))

    def view(self):
        with self.lock:
            return {peer: dict(values) for peer, values in self.conflicts.items()}
