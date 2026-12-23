#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""User-level installer. Snapshots stay outside the versioned source tree."""
import argparse
from datetime import datetime
from filecmp import cmp
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "services"))
import niebla_core as core
import niebla_memory

BINS = core.HOME / ".local/bin"
DEST = core.DATA / "niebla-suite"
BACKUPS = core.STATE / "backups"
ORIGINAL = core.STATE / "baseline"
PACKAGE = ("install.py", "services", "ui", "firefox", "plasma", "kwin", "boot", "desktop", "tools", "VERSION")
LIBEXEC_ASSETS = ("niebla-sistema.py", "niebla-media.py", "niebla-proyectos.py", "niebla_features.py",
                  "niebla_codex.py", "niebla_codex_resume.py")
DESKTOP_ASSETS = {"NieblaCiruela.colors": "color-schemes", "NieblaCrepusculo": "icons",
                  "NieblaCrepusculo.colorscheme": "konsole",
                  "NieblaCrepusculo.profile": "konsole",
                  "local.niebla.spectrum.desktop": "applications"}
APPS = {
    "local.niebla.settings": ("Niebla Settings", "preferences-desktop", "niebla-settings", "Settings;DesktopSettings;"),
    "local.niebla.clipboard": ("Portapapeles · Niebla", "edit-paste", "niebla-clipboard", "Utility;"),
    "niebla-spotlight": ("Niebla Spotlight", "system-search", "niebla-spotlight", "Utility;"),
    # Retain the old launcher's identifier so task pins still resolve.
    "niebla-modulos": ("Módulos de Niebla", "preferences-desktop", "niebla-settings", "Settings;DesktopSettings;"),
    "niebla-proyectos": ("Proyectos · Niebla", "folder-development", "niebla-projects", "Development;"),
}
BIN_NAMES = [*{definition[2] for definition in APPS.values()}, "niebla-run", "niebla-modulos"]
CONFS = ["plasma-org.kde.plasma.desktop-appletsrc", "kdeglobals", "kwinrc", "kwinrulesrc", "plasmarc",
         "kglobalshortcutsrc", "krunnerrc", "klipperrc", "plasmanotifyrc", "kscreenlockerrc", "plasmashellrc",
         "dolphinrc"]
SUITE_SERVICES = {
    "org.niebla.Spotlight": DEST / "services/spotlight.py",
    "org.niebla.Sistema": core.HOME / ".local/libexec/niebla-sistema.py",
    "org.niebla.Media": core.HOME / ".local/libexec/niebla-media.py",
}
LIBEXEC = core.HOME / ".local/libexec"
LINK_UNIT = core.CONFIG / "systemd/user" / core.LINK_UNIT
LINK_SESSION = core.CONFIG / "systemd/user/graphical-session.target.d/40-niebla-link.conf"


def package_target(asset):
    if asset.name == "local.niebla.horas":
        return core.DATA / "plasma/wallpapers" / asset.name
    if asset.name == "aurorae-Niebla":
        return core.DATA / "aurorae/themes/Niebla"
    if asset.parent.name == "kwin":
        category = "effects" if asset.name == "niebla-gesto" else "scripts"
        return core.DATA / "kwin" / category / asset.name
    if asset.name == "niebla-crepusculo":
        return core.DATA / "plasma/desktoptheme" / asset.name
    return core.DATA / "plasma/plasmoids" / asset.name


def managed():
    files = [core.CONFIG / name for name in CONFS]
    files.append(core.NIEBLA / "profiles.json")
    files.append(core.NIEBLA / "active.json")
    files.append(core.NIEBLA / "local.json")
    files.append(core.NIEBLA / "weather.json")
    files.extend((core.LINK_ENABLED, LINK_UNIT, LINK_SESSION))
    files.extend(package_target(path) for category in ("plasma", "kwin") for path in (ROOT / category).iterdir() if path.is_dir())
    files.extend(LIBEXEC / name for name in LIBEXEC_ASSETS)
    files.extend(core.DATA / "applications" / (name + ".desktop") for name in (*APPS, "niebla-settings", "niebla-clipboard"))
    files.extend(BINS / name for name in BIN_NAMES)
    files.extend(core.DATA / "dbus-1/services" / (name + ".service") for name in SUITE_SERVICES)
    files.append(core.DATA / "krunner/dbusplugins/org.kde.niebla-spotlight.desktop")
    files.extend(DEST / name for name in PACKAGE)
    files.extend(core.DATA / folder / name for name, folder in DESKTOP_ASSETS.items())
    # Permite restaurar snapshots creados antes del cambio de nombre de la paleta.
    files.append(core.DATA / "color-schemes/NieblaArchivos.colors")
    files.extend(core.CONFIG / "gtk-4.0" / name for name in ("gtk.css", "niebla-window-controls.css"))
    return list(dict.fromkeys(files))


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    elif not dest.is_file() or not cmp(source, dest, shallow=False):
        shutil.copy2(source, dest)


def backup(name=None, legacy=None):
    private_directory(BACKUPS)
    name = name or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = BACKUPS / name
    target.mkdir(mode=0o700)
    entries = []
    for index, path in enumerate(managed()):
        source = path
        if legacy:
            old = legacy / path.name
            if (legacy / (path.name + ".ausente")).is_file():
                entries.append({"path": str(path), "asset": None})
                continue
            if old.exists():
                source = old
        asset = str(index) if source.exists() else None
        entries.append({"path": str(path), "asset": asset})
        if asset:
            copy(source, target / asset)
    memory = niebla_memory.location()
    if memory.exists() or memory.is_symlink():
        niebla_memory.copy_notes(memory, target / "memory")
    core.write_json(target / "manifest.json", entries)
    return name


def snapshot_folder(name):
    if not name or not re.fullmatch(r"[\w.-]+", name) or name in (".", ".."):
        raise ValueError("Identificador inválido")
    return BACKUPS / name


def restore_memory(name):
    folder = snapshot_folder(name)
    source = folder / "memory"
    if not (folder / "manifest.json").is_file() or source.is_symlink() or not source.is_dir():
        raise ValueError("La copia no contiene memoria de Niebla")
    print("Memoria previa archivada en:", backup())
    niebla_memory.restore(source)


def restore(name, archive=True):
    folder = snapshot_folder(name)
    entries = json.loads((folder / "manifest.json").read_text())
    allowed = set(map(str, managed()))
    for entry in entries:
        asset = entry["asset"]
        if entry["path"] not in allowed or asset is not None and not re.fullmatch(r"\d+", asset):
            raise ValueError("Ruta de recuperación ajena a Niebla")
    if archive:
        print("Estado previo archivado:", backup())
    if LINK_UNIT.exists():
        core.command("systemctl", "--user", "stop", core.LINK_UNIT)
    # Snapshots made before Link have no entries for its installed files.
    if not any(entry["path"] == str(LINK_UNIT) for entry in entries):
        for path in (core.LINK_ENABLED, LINK_UNIT, LINK_SESSION):
            path.unlink(missing_ok=True)
    for entry in entries:
        path = Path(entry["path"])
        flag = entry["asset"]
        if flag is not None:
            copy(folder / flag, path)
        elif path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    core.command("systemctl", "--user", "daemon-reload")
    if LINK_UNIT.exists() and core.LINK_ENABLED.exists():
        core.command("systemctl", "--user", "start", core.LINK_UNIT)
    core.command("systemctl", "--user", "restart", "plasma-plasmashell.service", timeout=15)
    core.command("systemctl", "--user", "stop", "plasma-krunner.service", check=False)
    core.kwin("reconfigure")


def compatibility():
    required = ["busctl", "kpackagetool6", "plasmashell", "kwriteconfig6", "kreadconfig6", "kcmshell6",
                "wpctl", "pactl", "qtpaths6", "ksystemstats"]
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise RuntimeError("Dependencias ausentes: " + ", ".join(missing))
    qml_dir = Path(core.command("qtpaths6", "--query", "QT_INSTALL_QML"))
    if not (qml_dir / "org/kde/ksysguard/sensors/qmldir").is_file():
        raise RuntimeError("Falta el módulo QML org.kde.ksysguard.sensors (paquete libksysguard en Fedora).")
    try:
        from gi.repository import Gio  # noqa: F401
        from PySide6 import QtQml  # noqa: F401
    except ImportError as error:
        raise RuntimeError(
            "Python dependencies could not be loaded. On Fedora, check python3-gobject and python3-pyside6."
        ) from error
    info = core.command("plasmashell", "--version")
    version = re.search(r"(\d+)\.(\d+)", info)
    if not version or tuple(map(int, version.groups())) < (6, 8):
        raise RuntimeError("Se requiere Plasma 6.8 o posterior")
    if os.environ.get("XDG_SESSION_TYPE") != "wayland" and not os.environ.get("WAYLAND_DISPLAY"):
        raise RuntimeError("Se requiere una sesión Wayland")
    print(info + " · Wayland")


def text(path, content, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_text() != content:
        temporary = path.with_name("." + path.name + ".niebla.tmp")
        temporary.write_text(content)
        temporary.chmod(mode)
        temporary.replace(path)


def install_link():
    def unit_path(path):
        return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'

    text(LINK_UNIT, f"""[Unit]
Description=Niebla Link
PartOf=graphical-session.target
After=plasma-core.target
ConditionPathExists={str(core.LINK_ENABLED).replace("%", "%%")}

[Service]
Type=dbus
BusName=org.niebla.Link
ExecStart=/usr/bin/python3 {unit_path(DEST / "services/niebla_link.py")}
UMask=0077
NoNewPrivileges=yes
Restart=on-failure
RestartSec=5
TimeoutStopSec=8
""")
    text(LINK_SESSION, f"[Unit]\nWants={core.LINK_UNIT}\n")
    core.command("systemctl", "--user", "daemon-reload")
    if core.LINK_ENABLED.exists():
        core.command("systemctl", "--user", "try-restart", core.LINK_UNIT)


def register_shortcut():
    kga = "org.kde.kglobalaccel"
    interface = "org.kde.KGlobalAccel"
    path = "/kglobalaccel"
    action = ["4", "org.kde.krunner.desktop", "_launch", "KRunner", "KRunner"]
    key = 0x10000020
    current = core.bus(kga, path, interface, "shortcut", "as", *action)[0]
    if key in current:
        return
    occupied = core.bus(kga, path, interface, "getGlobalShortcutsByKey", "i", key)[0]
    if occupied:
        print("Meta+Espacio está asignado. Se conservó su acción actual.")
        return
    core.bus(kga, path, interface, "setForeignShortcut", "asai", *action, len(current) + 1, *current, key)


def configure_layout(hide_folder):
    blank = core.DATA / "niebla/desktop-view"
    blank.mkdir(mode=0o700, parents=True, exist_ok=True)
    source = r'''
const top = (align) => panels().find(p => p.location === "top" && p.alignment === align);
function panel(location, alignment, height, widgets) {
    const p = new Panel;
    p.location = location;
    p.alignment = alignment;
    p.height = height;
    p.lengthMode = "fit";
    p.floating = true;
    for (const widget of widgets) p.addWidget(widget);
    return p;
}
function ensure(p, id) {
    return p.widgets().find(w=>w.type===id) || p.addWidget(id);
}
const left = top("left") || panel("top","left",34,["org.kde.plasma.kickerdash","local.niebla.spaces"]);
const center = top("center") || panel("top","center",34,[]);
const right = top("right") || panel("top","right",34,["org.kde.plasma.systemtray"]);
const existingClock = center.widgets().filter(a=>a.type==="org.kde.plasma.digitalclock");
if (!ensure(center,"local.niebla.isla"))
    throw new Error("No se pudo crear el reloj de Niebla");
for(const item of existingClock) item.remove();
ensure(left,"local.niebla.proyectos");
ensure(right,"local.niebla.clima");
ensure(right,"local.niebla.control");
const nativeDock = panels().find(p=>p.location==="bottom"&&p.widgets().some(a=>a.type==="org.kde.plasma.icontasks"));
if (nativeDock) {
    ensure(nativeDock,"local.niebla.dockmotion");
} else {
    const dock = panel("bottom","center",60,["org.kde.plasma.icontasks","local.niebla.dockmotion"]);
    dock.hiding = "dodgewindows";
}
const desktop = desktops().find(d=>d.screen===0);
if (desktop) {
    desktop.currentConfigGroup=["General"];
    if (BLANK && desktop.readConfig("url", "") !== BLANK) {
        desktop.writeConfig("url", BLANK);
        desktop.reloadConfig();
    }
    if (desktop.wallpaperPlugin!=="local.niebla.horas") desktop.wallpaperPlugin="local.niebla.horas";
}
'''
    core.plasma(source.replace("BLANK", json.dumps(blank.as_uri() if hide_folder else "")), timeout=25)
    # Apply the containment settings before creating the applet so a reload cannot discard it.
    core.plasma(r'''
const desktop = desktops().find(d=>d.screen===0);
if (desktop && !desktop.widgets().some(w=>w.type==="local.niebla.media")) {
    const area = screenGeometry(desktop.screen);
    const margin = 24;
    const width = Math.min(422, Math.max(320, area.width - 2 * margin));
    const height = 246;
    const music = desktop.addWidget("local.niebla.media", Math.max(0, area.width - width - margin),
                                    margin, width, height);
    if (!music || !music.id)
        throw new Error("No se pudo crear el widget musical de Niebla");
}
''', timeout=25)



def configure_file_appearance():
    core.command("plasma-apply-colorscheme", "NieblaCiruela", check=False)
    if core.read("dolphinrc", "UiSettings", "ColorScheme") == "NieblaArchivos":
        core.write("dolphinrc", "UiSettings", "ColorScheme")

    icon_switch = Path("/usr/libexec/plasma-changeicons")
    if core.read("kdeglobals", "Icons", "Theme") == "NieblaCrepusculo":
        # plasma-changeicons omite la recarga si ya está seleccionado el tema.
        core.command("busctl", "--user", "emit", "/KIconLoader", "org.kde.KIconLoader", "iconChanged", "i", "0")
    elif icon_switch.is_file():
        core.command(icon_switch, "NieblaCrepusculo")
    else:
        core.write("kdeglobals", "Icons", "Theme", "NieblaCrepusculo")


def configure_gtk_window_controls():
    # Breeze sincroniza los botones de KWin con GTK 3. GTK 4 dibuja sus controles.
    directory = core.CONFIG / "gtk-4.0"
    stylesheet = directory / "gtk.css"
    statement = '@import "niebla-window-controls.css";'
    copy(ROOT / "desktop/gtk4-window-controls.css", directory / "niebla-window-controls.css")
    current = stylesheet.read_text() if stylesheet.exists() else ""
    if statement not in current.splitlines():
        if stylesheet.is_symlink():
            stylesheet = stylesheet.resolve(strict=True)
        mode = stat.S_IMODE(stylesheet.stat().st_mode) if stylesheet.exists() else 0o644
        text(stylesheet, statement + "\n" + current, mode)


def configure_window_decoration():
    group = "org.kde.kdecoration2"
    for key, value in {
        "library": "org.kde.kwin.aurorae.v2",
        "theme": "__aurorae__svg__Niebla",
        "ButtonsOnLeft": "XIA",
        "ButtonsOnRight": "",
    }.items():
        core.write("kwinrc", group, key, value)

    # Migra las reglas de Niebla que imponían un marco a aplicaciones con barra propia.
    rules = core.CONFIG / "kwinrulesrc"
    if not rules.is_file():
        return
    legacy_classes = {
        "Controles de Niebla en Codex": "chatgpt",
        "Controles de Niebla en Firefox": "org.mozilla.firefox",
    }
    groups = core.read(rules, "General", "Order").split(",")
    for group in filter(None, groups):
        app = core.read(rules, group, "wmclass").casefold()
        if group == "niebla-chatgpt-decoration":
            expected = "chatgpt"
        elif core.read(rules, group, "wmclassmatch") == "1":
            expected = legacy_classes.get(core.read(rules, group, "Description"))
        else:
            continue
        if app == expected and core.read(rules, group, "decorationpolicy") == "server":
            core.write(rules, group, "decorationpolicy", "client-preference")


def install(args, snapshot=None):
    private_directory(core.STATE)
    if not ORIGINAL.exists():
        name = snapshot if snapshot and not args.baseline else backup(legacy=args.baseline)
        ORIGINAL.write_text(name + "\n")
    for key in PACKAGE:
        if ROOT != DEST:
            copy(ROOT / key, DEST / key)
    for category in ("plasma", "kwin"):
        for asset in (ROOT / category).iterdir():
            if asset.is_dir():
                copy(asset, package_target(asset))
    for name, directory in DESKTOP_ASSETS.items():
        copy(ROOT / "desktop" / name, core.DATA / directory / name)
    for name in LIBEXEC_ASSETS:
        copy(ROOT / "services" / name, LIBEXEC / name)
    for name, file in SUITE_SERVICES.items():
        exec_command = f'/usr/bin/python3 "{file}"'
        text(core.DATA / "dbus-1/services" / (name + ".service"), f"[D-BUS Service]\nName={name}\nExec={exec_command}\n")
    install_link()
    copy(ROOT / "services/org.kde.niebla-spotlight.desktop", core.DATA / "krunner/dbusplugins/org.kde.niebla-spotlight.desktop")
    commands = {
        "niebla-settings": f'exec /usr/bin/python3 "{DEST}/services/application.py" "$@"',
        "niebla-clipboard": f'exec /usr/bin/python3 "{DEST}/services/application.py" --clipboard "$@"',
        "niebla-spotlight": 'exec busctl --user call org.kde.krunner /App org.kde.krunner.App display',
        "niebla-projects": f'exec /usr/bin/python3 "{LIBEXEC}/niebla-proyectos.py" "$@"',
        "niebla-run": f'exec /usr/bin/python3 "{LIBEXEC}/niebla-proyectos.py" run "$@"',
        "niebla-modulos": f'exec "{BINS}/niebla-settings" "$@"',
    }
    for name, line in commands.items():
        text(BINS / name, "#!/usr/bin/bash\n" + line + "\n", 0o755)
    for name, definition in APPS.items():
        title, icon, binary, categories = definition
        contents = f'[Desktop Entry]\nType=Application\nName={title}\nIcon={icon}\nExec="{BINS / binary}"\nTerminal=false\nCategories={categories}\n'
        if name == "niebla-modulos":
            contents += "NoDisplay=true\n"
        text(core.DATA / "applications" / (name + ".desktop"), contents)
    for legacy in ("niebla-settings", "niebla-clipboard"):
        path = core.DATA / "applications" / (legacy + ".desktop")
        if path.exists():
            path.unlink()
    if args.project_root:
        path = core.NIEBLA / "local.json"
        settings = core.read_json(path, {})
        if not isinstance(settings, dict):
            settings = {}
        settings["project_root"] = str(args.project_root.resolve())
        core.write_json(path, settings)
    core.write("krunnerrc", "General", "FreeFloating", True)
    core.write("krunnerrc", "Plugins", "niebla-spotlightEnabled", True)
    core.write("kwinrc", "Plugins", "niebla-autoEnabled", True)
    core.write("kwinrc", "Plugins", "niebla-gestoEnabled", True)
    if args.layout:
        configure_layout(args.empty_desktop)
    if args.apply_appearance:
        core.write("plasmarc", "Theme", "name", "niebla-crepusculo")
        configure_window_decoration()
        configure_gtk_window_controls()
        core.write("kwinrc", "Plugins", "magiclampEnabled", True)
        configure_file_appearance()
        core.write("kscreenlockerrc", "Greeter", "WallpaperPlugin", "local.niebla.horas")
        group = ["--group", "Greeter", "--group", "Wallpaper", "--group", "local.niebla.horas", "--group", "General"]
        for key, value in {"LockMode": "true", "Schedule": "night", "PauseOnBattery": "true"}.items():
            core.command("kwriteconfig6", "--notify", "--file", "kscreenlockerrc", *group, "--key", key, value)

    core.command("systemctl", "--user", "stop", "plasma-krunner.service", check=False)
    register_shortcut()
    core.kwin("reconfigure")
    print("Niebla " + (ROOT / "VERSION").read_text().strip() + " instalado")


def setup(args):
    print("Install the Niebla appearance, floating panels, wallpaper and widgets for this user.")
    print("A private recovery snapshot will be saved before installing.")
    try:
        answer = input("Continue? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().casefold() not in {"y", "yes", "s", "sí", "si"}:
        print("Installation cancelled.")
        return

    snapshot = backup()
    print(f"Recovery snapshot: {snapshot}", flush=True)
    print(f"Restore this snapshot with ./install.py restore {snapshot}", flush=True)
    args.layout = True
    args.apply_appearance = True
    install(args, snapshot)
    print("If Plasma still shows cached styles, sign out and log in again when ready.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["setup", "install", "check", "backup", "restore", "uninstall", "memory", "restore-memory"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--project-root", type=Path)
    parser.add_argument("--layout", action="store_true")
    parser.add_argument("--apply-appearance", action="store_true")
    parser.add_argument("--empty-desktop", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == "check":
        compatibility()
    elif args.action == "memory":
        niebla_memory.setup()
    elif args.action == "restore-memory":
        restore_memory(args.name)
    elif args.action == "backup":
        print(backup())
    elif args.action == "restore":
        restore(args.name)
    elif args.action == "uninstall":
        restore(ORIGINAL.read_text().strip())
    else:
        if os.geteuid() == 0:
            raise RuntimeError("Run the installer as your desktop user.")
        if args.project_root and not args.project_root.is_dir():
            raise RuntimeError("La carpeta de proyectos no existe")
        compatibility()
        if args.action == "setup":
            setup(args)
        else:
            install(args)

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
