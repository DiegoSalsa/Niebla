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


def listening_sockets():
    try:
        result = subprocess.run(["ss", "-H", "-ltnp"], capture_output=True, text=True, timeout=1)
    except (OSError, subprocess.SubprocessError):
        return {}
    sockets = {}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        port = fields[3].rsplit(":", 1)[-1]
        if port.isdecimal():
            for pid in re.findall(r"\bpid=(\d+)\b", line):
                sockets.setdefault(int(pid), set()).add(int(port))
    return sockets


def listening_ports(pid, sockets):
    if not pid:
        return []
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
    return sorted({port for child in descendants for port in sockets.get(child, ())})[:6]


def git_branch(path):
    try:
        result = subprocess.run(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True, timeout=0.7)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()[:88] if result.returncode == 0 else ""


def project_paths(home=None, config=None, data=None):
    home = HOME if home is None else home
    config = CONFIG if config is None else config
    data = DATA if data is None else data
    known = read(data / "proyectos.json", [])
    registration = read(config / "local.json", {})
    configured = set()
    if isinstance(registration, dict):
        roots = registration.get("project_roots", [])
        if isinstance(roots, list):
            configured.update(Path(root).expanduser() for root in roots if isinstance(root, str) and root)
        root = registration.get("project_root")
        if isinstance(root, str) and root:
            configured.add(Path(root).expanduser())
    paths = {Path(value).expanduser() for value in known if isinstance(value, str) and value} if isinstance(known, list) else set()
    markers = (".git", "package.json", "pyproject.toml", "Cargo.toml", "compose.yaml",
               "compose.yml", "docker-compose.yaml", "docker-compose.yml")
    for folder in configured | {home / "Proyectos", home / "Projects", home / "src"}:
        if not folder.is_dir():
            continue
        try:
            children = {child for child in folder.iterdir() if child.is_dir()
                        and any((child / marker).exists() for marker in markers)}
        except OSError:
            continue
        if any((folder / marker).exists() for marker in markers):
            paths.add(folder)
        elif folder in configured and not children:
            paths.add(folder)
        paths.update(children)
    return sorted({path.resolve() for path in paths if path.is_dir()}, key=lambda path: (path.name.casefold(), str(path)))


def project_for_path(path, paths):
    return next((parent for parent in (path, *path.parents) if parent in paths), None)


def projects():
    paths = set(project_paths())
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
            location = Path(path).resolve()
            root = project_for_path(location, paths) or location
            paths.add(root)
            active.setdefault(root, []).append(row)
    sockets = listening_sockets() if paths else {}
    external_ports = {}
    for pid, ports in sockets.items():
        try:
            location = Path(f"/proc/{pid}/cwd").readlink()
        except OSError:
            continue
        root = project_for_path(location, paths)
        if root is not None:
            external_ports.setdefault(root, set()).update(ports)
    entries = []
    for path in sorted(paths, key=lambda item: (item not in active and item not in external_ports, item.name.casefold(), str(item)))[:12]:
        running = active.get(path, [])
        ports = set(external_ports.get(path, ()))
        ports.update(port for row in running for port in listening_ports(row.get("pid"), sockets))
        entries.append({"name": path.name, "path": str(path), "branch": git_branch(path),
                        "running": len(running), "ports": sorted(ports), "task": str(running[0].get("tarea", "")) if running else ""})
    return {"entries": entries}
