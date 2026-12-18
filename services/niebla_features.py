# SPDX-License-Identifier: MIT
"""Small, on-demand data sources for the weather and project panels."""
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import urlopen

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "niebla"
DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "niebla"
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "niebla"
FORECAST = "https://api.open-meteo.com/v1/forecast"


def read(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def weather_settings():
    data = read(CONFIG / "weather.json", {})
    if not isinstance(data, dict):
        return None
    try:
        latitude = round(float(data["latitude"]), 1)
        longitude = round(float(data["longitude"]), 1)
        if data.get("enabled") is True and -90 <= latitude <= 90 and -180 <= longitude <= 180:
            return latitude, longitude, str(data.get("city") or "Clima local")[:36]
    except (TypeError, ValueError, KeyError):
        pass
    return None


def wet_code(code):
    return code in {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


def forecast(settings):
    if not settings:
        return {"status": "disabled"}
    latitude, longitude, city = settings
    query = urlencode({
        "latitude": latitude, "longitude": longitude, "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,weather_code,cloud_cover,rain,showers",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
    })
    try:
        with urlopen(FORECAST + "?" + query, timeout=6) as response:
            payload = json.loads(response.read(65536))
        current = payload["current"]
        daily = payload["daily"]
        code = int(current["weather_code"])
        wetness = max(0.0, min(1.0, (float(current["rain"]) + float(current["showers"])) / 1.2))
        return {"status": "ready", "city": city, "stamp": int(time.time()),
                "temperature": round(float(current["temperature_2m"])), "code": code,
                "rain": max(0.27 if wet_code(code) else 0, wetness),
                "cloud": max(0, min(100, int(current["cloud_cover"]))),
                "days": [{"date": date, "code": int(weather), "low": round(float(low)),
                          "high": round(float(high)), "probability": int(chance)}
                         for date, weather, low, high, chance in zip(
                             daily["time"], daily["weather_code"], daily["temperature_2m_min"],
                             daily["temperature_2m_max"], daily["precipitation_probability_max"])]}
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return {"status": "offline", "city": city}


def process_start(pid):
    try:
        return Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, ValueError, IndexError, TypeError):
        return ""


def listening_ports(pid):
    if not pid:
        return []
    try:
        result = subprocess.run(["ss", "-H", "-ltnp"], capture_output=True, text=True, timeout=1)
    except (OSError, subprocess.SubprocessError):
        return []
    owned = re.compile(r"\bpid=(\d+)\b")
    descendants = {int(pid)}
    pending = [int(pid)]
    while pending and len(descendants) < 100:
        child = pending.pop()
        try:
            children = Path(f"/proc/{child}/task/{child}/children").read_text().split()
        except OSError:
            continue
        for entry in children:
            if entry.isdecimal() and int(entry) not in descendants:
                descendants.add(int(entry))
                pending.append(int(entry))
    return sorted({
        int(line.split()[3].rsplit(":", 1)[1])
        for line in result.stdout.splitlines()
        if len(line.split()) >= 5 and line.split()[3].rsplit(":", 1)[-1].isdigit()
        and any(int(match) in descendants for match in owned.findall(line))
    })[:6]


def git_branch(path):
    try:
        result = subprocess.run(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True, timeout=0.7)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()[:88] if result.returncode == 0 else ""


def projects():
    known = read(DATA / "proyectos.json", [])
    registration = read(CONFIG / "local.json", {})
    registered = registration.get("project_root") if isinstance(registration, dict) else None
    paths = {Path(value).expanduser() for value in known if isinstance(value, str)} if isinstance(known, list) else set()
    for root in filter(None, (registered, HOME / "Proyectos", HOME / "Projects", HOME / "src")):
        folder = Path(root).expanduser()
        if folder.is_dir():
            if root == registered:
                paths.add(folder)
            try:
                paths.update(child for child in folder.iterdir() if child.is_dir()
                             and any((child / name).exists() for name in (".git", "package.json", "pyproject.toml", "Cargo.toml", "compose.yaml")))
            except OSError:
                continue
    active = {}
    try:
        recent = sorted((STATE / "sesiones").glob("*.json"), reverse=True)[:60]
    except OSError:
        recent = []
    for file in recent:
        row = read(file, {})
        path = row.get("ruta") if isinstance(row, dict) else None
        if not isinstance(path, str) or not Path(path).is_dir():
            continue
        if not row.get("fin") and row.get("identidad") and row["identidad"] == process_start(row.get("pid", 0)):
            root = Path(path).resolve()
            paths.add(root)
            active.setdefault(str(root), []).append(row)
    entries = []
    paths = {path.resolve() for path in paths if path.is_dir()}
    for path in sorted(paths, key=lambda item: (str(item) not in active, item.name.casefold()))[:12]:
        running = active.get(str(path), [])
        ports = sorted({port for row in running for port in listening_ports(row.get("pid"))})
        entries.append({"name": path.name, "path": str(path), "branch": git_branch(path),
                        "running": len(running), "ports": ports, "task": str(running[0].get("tarea", "")) if running else ""})
    return {"entries": entries}
