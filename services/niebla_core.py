# SPDX-License-Identifier: MIT
"""Local settings shared by Niebla's QML application and KRunner provider."""
import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share"))
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "niebla"
XDG_RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
HERE = Path(__file__).resolve().parent.parent
NIEBLA = CONFIG / "niebla"
LINK_ENABLED = NIEBLA / "link-enabled"
LINK_UNIT = "niebla-link.service"
PROFILES = {
    "desarrollo": {"name": "Desarrollo", "speed": "0.85", "silence": False, "battery": True,
                   "cover": True, "schedule": "solar", "island": True, "control": True, "tiling": True, "energy": "balanced"},
    "cotidiano": {"name": "Cotidiano", "speed": "1.05", "silence": False, "battery": True,
                  "cover": True, "schedule": "solar", "island": True, "control": True, "tiling": False, "energy": "balanced"},
    "concentracion": {"name": "Concentración", "speed": "0.9", "silence": True, "battery": True,
                      "cover": True, "schedule": "solar", "island": False, "control": True, "tiling": False, "energy": "balanced"},
    "ahorro": {"name": "Ahorro de batería", "speed": "0.5", "silence": False, "battery": True,
               "cover": True, "schedule": "solar", "island": False, "control": True, "tiling": False, "energy": "power-saver"},
}


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def write_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def command(*args, check=True, timeout=4):
    return subprocess.run(args, text=True, capture_output=True, check=check, timeout=timeout).stdout.strip()


def spawn(*args):
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def bus(service, path, interface, method, signature=None, *args, system=False, timeout=4):
    call = ["busctl", "--system" if system else "--user", "--json=short", "call", service, path, interface, method]
    if signature:
        call.extend([signature, *map(str, args)])
    output = command(*call, timeout=timeout)
    return json.loads(output).get("data") if output else None


def read(keyfile, group, key, default=""):
    return command("kreadconfig6", "--file", str(keyfile), "--group", group, "--key", key, "--default", default)


def write(keyfile, group, key, value=None):
    args = ["kwriteconfig6", "--notify", "--file", str(keyfile), "--group", group, "--key", key]
    command(*args, "--delete" if value is None else str(value).lower() if isinstance(value, bool) else str(value))


def plasma(script, *, timeout=4):
    return bus("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "evaluateScript", "s", script, timeout=timeout)


def kwin(method, *args):
    return bus("org.kde.KWin", "/KWin", "org.kde.KWin", method, *args)


def shortcut(name):
    return bus("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component", "invokeShortcut", "s", name)


def desktop_path():
    return Path(command("xdg-user-dir", "DESKTOP"))


def registered_project_root():
    registration = read_json(NIEBLA / "local.json", {})
    return Path(registration.get("project_root", str(HOME / "Proyectos"))).expanduser()


def project_paths():
    registration = read_json(DATA / "niebla/proyectos.json", [])
    project_root = registered_project_root()
    roots = [HOME / "Proyectos", HOME / "Projects", HOME / "src", project_root]
    found = {Path(p).expanduser() for p in registration if isinstance(p, str)}
    if project_root.is_dir():
        found.add(project_root)
    for root in roots:
        if root.is_dir():
            found.update(child for child in root.iterdir() if child.is_dir() and
                         any((child / marker).exists() for marker in (".git", "package.json", "pyproject.toml", "Cargo.toml", "compose.yaml")))
    return sorted({p.resolve() for p in found if p.is_dir()}, key=lambda p: (p.name.casefold(), str(p)))[:40]


def control_system(name, value):
    bus("org.niebla.Sistema", "/org/niebla/Sistema", "org.niebla.Sistema", "Lease")
    bus("org.niebla.Sistema", "/org/niebla/Sistema", "org.niebla.Sistema", "Apply", "ss", name, value)


def change_module(key, enabled):
    now = "true" if enabled else "false"
    if key == "island":
        return plasma("const p=panels().find(p=>p.location==='top'&&p.alignment==='center');"
                      "const a=p?.widgets().find(w=>w.type==='local.niebla.isla');"
                      "if(!a)throw new Error('Reloj Niebla ausente');"
                      "a.currentConfigGroup=['General'];a.writeConfig('ActivitiesEnabled'," + now + ");a.reloadConfig();")
    if key == "media":
        return plasma("const p=desktops().find(d=>d.screen===0);"
                      "const a=p?.widgets().find(w=>w.type==='local.niebla.media');"
                      "if(!a)throw new Error('Widget musical ausente');"
                      "a.currentConfigGroup=['General'];a.writeConfig('Enabled'," + now + ");a.reloadConfig();")
    if key == "control":
        plugin, container = {
            "control": ("local.niebla.control", "panels().find(p=>p.location==='top'&&p.alignment==='right')"),
        }[key]
        return plasma(f"const p={container};const id={json.dumps(plugin)};const on={now};"
                      "if(!p)throw new Error('Contenedor no encontrado');"
                      "const a=p.widgets().find(w=>w.type===id);if(on&&!a)p.addWidget(id);if(!on&&a)a.remove();")
    if key == "gesture":
        write("kwinrc", "Plugins", "niebla-gestoEnabled", enabled)
        return bus("org.kde.KWin", "/Effects", "org.kde.kwin.Effects", "loadEffect" if enabled else "unloadEffect", "s", "niebla-gesto")
    if key == "tiling":
        write("kwinrc", "Script-niebla-auto", "StartTiled", enabled)
        return shortcut("NieblaAutoEnable" if enabled else "NieblaAutoDisable")
    if key == "blur":
        write("kwinrc", "Plugins", "blurEnabled", enabled)
        return kwin("reconfigure")
    raise ValueError("Módulo no reconocido")


def wallpaper(key, value):
    keys = {"battery": "PauseOnBattery", "cover": "PauseWhenCovered", "schedule": "Schedule"}
    if key not in keys or key == "schedule" and value not in ("solar", "clock", "dawn", "day", "dusk", "night"):
        raise ValueError("Ajuste de fondo no reconocido")
    desk = plasma("const d=desktops().find(x=>x.screen===0);print(d?.id);")
    desk = desk[0] if isinstance(desk, list) else desk
    if not str(desk).isdecimal():
        raise RuntimeError("Escritorio principal no encontrado")
    name = "plasma-org.kde.plasma.desktop-appletsrc"
    command("kwriteconfig6", "--notify", "--file", name, "--group", "Containments", "--group", str(desk),
            "--group", "Wallpaper", "--group", "local.niebla.horas", "--group", "General",
            "--key", keys[key], json.dumps(value) if isinstance(value, bool) else value)
    plasma("const d=desktops().find(x=>x.screen===0);"
           "if(d?.wallpaperPlugin==='local.niebla.horas')d.reloadConfig();")


def current_profile():
    return read_json(NIEBLA / "active.json", {}).get("profile", "cotidiano")


def profiles():
    values = read_json(NIEBLA / "profiles.json", {})
    return {key: (default | values.get(key, {})) for key, default in PROFILES.items()}


def save_profile(key, field, value):
    if key not in PROFILES or field not in PROFILES[key] or field == "name":
        raise ValueError("Perfil no reconocido")
    default = PROFILES[key][field]
    if isinstance(default, bool) and not isinstance(value, bool):
        raise ValueError("Se espera un booleano")
    if field == "energy" and value not in ("balanced", "power-saver", "performance"):
        raise ValueError("Perfil energético inválido")
    if field == "schedule" and value not in ("solar", "clock", "dawn", "day", "dusk", "night"):
        raise ValueError("Horario inválido")
    if field == "speed" and str(value) not in ("0.5", "0.85", "0.9", "1.0", "1.05", "1.25"):
        raise ValueError("Factor de animación inválido")
    settings = read_json(NIEBLA / "profiles.json", {})
    settings.setdefault(key, {})[field] = value
    write_json(NIEBLA / "profiles.json", settings)


def use_profile(key):
    if key not in PROFILES:
        raise ValueError("Perfil no reconocido")
    change = profiles()[key]
    # Read current values rather than infer them from the preceding profile.
    change_module("tiling", change["tiling"])
    change_module("island", change["island"])
    change_module("control", change["control"])
    wallpaper("battery", change["battery"])
    wallpaper("cover", change["cover"])
    wallpaper("schedule", change["schedule"])
    write("kdeglobals", "KDE", "AnimationDurationFactor", change["speed"])
    kwin("reconfigure")
    control_system("profile", change["energy"])
    bus("org.niebla.Spotlight", "/org/niebla/Spotlight", "org.niebla.Spotlight", "SetFocus", "b", str(change["silence"]).lower())
    write_json(NIEBLA / "active.json", {"profile": key})
    return change["name"]
