#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Native Qt Quick entry points."""
import os
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

import niebla_core as core
from clipboard import Clipboard
from niebla_privacy import deny_text, sensitive_formats

SYSTEM_MODULES = {
    "fondo": "kcm_wallpaper", "colores": "kcm_colors", "iconos": "kcm_icons", "tipografia": "kcm_fonts",
    "paneles": "kcm_plasmadesktop", "animaciones": "kcm_kwin_effects", "atajos": "kcm_keys",
    "energia": "kcm_powerdevilprofilesconfig", "actualizaciones": "discover",
    "transparencias": "kcm_desktoptheme",
}


class Settings(QObject):
    made = Signal()
    notice = Signal(str)
    diagnosis = Signal(str)
    linkChanged = Signal()

    @Slot(result=bool)
    def linkEnabled(self):
        return core.LINK_ENABLED.is_file()

    @Slot(bool)
    def toggleLink(self, enabled):
        try:
            if enabled:
                missing = [tool for tool in ("avahi-browse", "avahi-publish", "openssl", "ip") if not shutil.which(tool)]
                if missing:
                    raise ValueError("Instala las dependencias de Niebla Link: " + ", ".join(missing))
                core.write_json(core.LINK_ENABLED, True)
                try:
                    core.command("systemctl", "--user", "start", core.LINK_UNIT, timeout=8)
                except (OSError, subprocess.SubprocessError):
                    core.LINK_ENABLED.unlink(missing_ok=True)
                    raise
            else:
                core.command("systemctl", "--user", "stop", core.LINK_UNIT, timeout=10)
                core.LINK_ENABLED.unlink(missing_ok=True)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.notice.emit(getattr(error, "stderr", None) or str(error))
        finally:
            self.linkChanged.emit()

    @Slot(result=str)
    def linkClipboardText(self):
        mime = QGuiApplication.clipboard().mimeData()
        if mime and mime.hasText() and not sensitive_formats(mime.formats()):
            text = mime.text()
            if len(text.encode()) <= 64000 and not deny_text(text) and "\x00" not in text:
                return text
        self.notice.emit("El portapapeles debe contener texto de hasta 64 kB que pueda compartirse.")
        return ""

    @Slot(str)
    def linkCopyText(self, text):
        if text:
            QGuiApplication.clipboard().setText(text)
            self.notice.emit("Texto recibido copiado al portapapeles.")

    @Slot()
    def openLinkInbox(self):
        inbox = core.STATE / "link/inbox"
        if inbox.is_dir():
            core.spawn("dolphin", str(inbox))

    @Slot(QUrl, result=str)
    def localPath(self, url):
        return url.toLocalFile()

    @Slot(result="QVariantList")
    def linkProjects(self):
        return [str(path) for path in core.project_paths()]

    @Slot(result="QVariantList")
    def linkAudioApplications(self):
        from niebla_link_audio import applications
        return applications()

    @Slot(result=str)
    def settingsRevision(self):
        paths = [core.NIEBLA / name for name in ("profiles.json", "active.json", "weather.json")]
        paths.extend(core.CONFIG / name for name in ("kdeglobals", "kwinrc", "plasma-org.kde.plasma.desktop-appletsrc"))
        stamps = []
        for path in paths:
            try:
                stamps.append(str(path.stat().st_mtime_ns))
            except OSError:
                stamps.append("0")
        return ":".join(stamps)

    @Slot(result=str)
    def active_profile(self):
        return core.current_profile()

    @Slot(result="QVariantMap")
    def snapshot(self):
        active = core.current_profile()
        values = core.profiles()
        try:
            result = core.plasma("""
                const top = (align) => panels().find(p=>p.location==="top"&&p.alignment===align);
                const clock = top("center")?.widgets().find(w=>w.type==="local.niebla.isla");
                const control = top("right")?.widgets().some(w=>w.type==="local.niebla.control");
                const d = desktops().find(d=>d.screen===0);
                const player = d?.widgets().find(w=>w.type==="local.niebla.media");
                const group = (widget, key, value) => {
                    if (!widget) return false;
                    widget.currentConfigGroup=["General"];
                    return widget.readConfig(key,value);
                };
                print(JSON.stringify({island:group(clock,"ActivitiesEnabled",true),control:!!control,
                     media:group(player,"Enabled",true)}));
            """)
            modules = json.loads(result[0])
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            modules = {}
        return {"profile": active, "profiles": values,
                "blur": core.read("kwinrc", "Plugins", "blurEnabled", "true") == "true",
                "gesture": core.read("kwinrc", "Plugins", "niebla-gestoEnabled", "true") == "true",
                "tiling": core.read("kwinrc", "Script-niebla-auto", "StartTiled", "false") == "true",
                "version": (Path(__file__).resolve().parent.parent / "VERSION").read_text().strip(), "modules": modules}

    @Slot(str)
    def open(self, name):
        if name == "panel":
            core.plasma("editMode = true;")
        elif name == "spotlight":
            core.bus("org.kde.krunner", "/App", "org.kde.krunner.App", "display")
        elif name == "clipboard":
            core.spawn(str(core.HOME / ".local/bin/niebla-clipboard"))
        elif name == "root":
            core.spawn("dolphin", str(core.STATE))
        elif name == "updates":
            core.spawn("plasma-discover", "--mode", "update")
        elif name in SYSTEM_MODULES:
            core.spawn("kcmshell6", SYSTEM_MODULES[name])

    @Slot(str, bool)
    def module(self, name, enabled):
        self.execute(lambda: core.change_module(name, enabled))

    @Slot(str, str)
    def wallpaper(self, name, value):
        setting = value == "true" if value in ("true", "false") else value
        self.execute(lambda: core.wallpaper(name, setting))

    @Slot(str)
    def profile(self, name):
        def begin():
            core.bus("org.niebla.Spotlight", "/org/niebla/Spotlight", "org.niebla.Spotlight", "ApplyProfile", "s", name)
        self.execute(begin, "Aplicando perfil")

    @Slot(str, str, "QVariant")
    def save(self, profile, field, value):
        self.execute(lambda: core.save_profile(profile, field, value), "Perfil guardado")

    @Slot(str)
    def power(self, name):
        self.execute(lambda: core.control_system("profile", name))

    @Slot()
    def backup(self):
        root = Path(__file__).resolve().parent.parent
        self.execute(lambda: core.command(str(root / "install.py"), "backup", timeout=45), "Respaldo creado")

    @Slot(result="QVariantList")
    def backups(self):
        folder = core.STATE / "backups"
        return sorted((p.name for p in folder.iterdir() if (p / "manifest.json").is_file()), reverse=True) if folder.exists() else []

    @Slot(str)
    def restore(self, name):
        if not re.fullmatch(r"[\w.-]+", name) or name in (".", ".."):
            return
        root = Path(__file__).resolve().parent.parent
        self.execute(lambda: core.command(str(root / "install.py"), "restore", name, timeout=45), "Configuración restaurada")

    @Slot()
    def diagnostics(self):
        lines = [core.command("plasmashell", "--version", check=False),
                 f"Sesión {os.environ.get('XDG_SESSION_TYPE', 'desconocida')}",
                 f"Perfil {core.current_profile()}"]
        output = core.command("busctl", "--user", "list", "--no-legend", check=False)
        for line in output.splitlines():
            columns = line.split()
            if columns and columns[0].startswith("org.niebla."):
                pid = columns[1]
                status = Path(f"/proc/{pid}/smaps_rollup")
                if status.is_file():
                    try:
                        pss = next(record.split()[1] for record in status.read_text().splitlines() if record.startswith("Pss:"))
                        lines.append(f"{columns[0]}   {int(pss)/1024:.1f} MiB PSS")
                    except (OSError, StopIteration):
                        continue
        self.diagnosis.emit("\n".join(lines))

    def execute(self, task, message="Configuración aplicada"):
        try:
            task()
            self.made.emit()
            self.notice.emit(message)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            self.notice.emit(str(error))


def main():
    mode = "clipboard" if "--clipboard" in sys.argv else "settings"
    QGuiApplication.setDesktopFileName(f"local.niebla.{mode}")
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("Portapapeles visual" if mode == "clipboard" else "Niebla Settings")
    if mode == "settings":
        process = Settings()
    else:
        process = Clipboard()
    QQuickStyle.setStyle("Fusion")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", process)
    if mode == "settings":
        engine.setInitialProperties({"section": 6} if "--link" in sys.argv else {})
    path = Path(__file__).resolve().parent.parent / "ui" / ("Clipboard.qml" if mode == "clipboard" else "Settings.qml")
    engine.load(QUrl.fromLocalFile(str(path)))
    if not engine.rootObjects():
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
