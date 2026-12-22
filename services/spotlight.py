#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""KRunner provider. Native runners still handle apps, files, commands and math."""
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import time
import unicodedata
from threading import Thread

from gi.repository import Gio, GLib
import niebla_core as core

SERVICE = "org.niebla.Spotlight"
PATH = "/org/niebla/Spotlight"
REMOTE = "org.kde.krunner1"
PROPERTIES = "org.freedesktop.DBus.Properties"
XML = """
<node>
 <interface name="org.kde.krunner1">
  <method name="Match"><arg type="s" direction="in"/><arg type="a(sssida{sv})" direction="out"/></method>
  <method name="Run"><arg type="s" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Actions"><arg type="a(sss)" direction="out"/></method>
 </interface>
 <interface name="org.niebla.Spotlight">
  <method name="OpenProject"><arg type="s" direction="in"/></method>
  <method name="OpenLink"/>
  <method name="ApplyProfile"><arg type="s" direction="in"/></method>
  <method name="SetFocus"><arg type="b" direction="in"/></method>
  <method name="ReloadProfile"/>
  <property name="Profile" type="s" access="read"/>
 </interface>
</node>
"""


def normalize(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(char)).strip()


def match(query):
    query = normalize(query)
    if len(query) < 2:
        return []
    actions = [
        ("settings", "Niebla Settings", "Apariencia, escritorio, rendimiento y sistema", "preferences-desktop"),
        ("clipboard", "Portapapeles visual", "Búsqueda, imágenes y favoritos", "edit-paste"),
        ("projects", "Proyectos · Niebla", "Registrar carpetas o abrir una sesión de desarrollo", "folder-development"),
    ]
    actions.extend(("profile:" + key, "Perfil " + value["name"], "Cambiar perfil de Niebla", "preferences-system-power-management")
                   for key, value in core.PROFILES.items())
    hits = []
    for key, name, detail, icon in actions:
        if query in normalize(name) or query == "niebla" or query in ("clip", "clipboard") and key == "clipboard":
            hits.append((key, name, detail, icon))
    projects = core.project_paths()
    head, _, tail = query.partition(" ")
    for root in projects:
        name = normalize(root.name)
        if head in ("repositorio", "repositorios", "repo") and (root / ".git").exists() and (not tail or tail in name):
            hits.append(("repository:" + root_id(root), "Repositorio " + root.name, "Abrir carpeta del repositorio", "vcs-normal"))
        elif head in ("proyecto", "proyectos") and (not tail or tail in name) or query in name:
            hits.append(("project:" + root_id(root), root.name, "Abrir proyecto", "folder-development"))
    return hits[:16]


def root_id(root):
    return sha256(str(root).encode()).hexdigest()[:16]


def set_focus(enabled):
    marker = core.NIEBLA / "focus.json"
    current = core.read("plasmanotifyrc", "DoNotDisturb", "Until")
    saved = core.read_json(marker, {})
    if enabled:
        if saved.get("set") == current:
            return
        # KDE's native DND still allows critical notifications according to its existing policy.
        if current:
            try:
                numbers = list(map(int, current.split(".")[0].split(",")))
                if datetime(*numbers) > datetime.now():
                    return
            except (TypeError, ValueError):
                pass
        until = datetime.now() + timedelta(hours=8)
        target = ",".join(str(value) for value in until.timetuple()[:6])
        core.write("plasmanotifyrc", "DoNotDisturb", "Until", target)
        core.write_json(marker, {"set": target, "previous": current})
    else:
        if saved.get("set") == current:
            core.write("plasmanotifyrc", "DoNotDisturb", "Until", saved.get("previous") or None)
        marker.unlink(missing_ok=True)


class Service:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.loop = GLib.MainLoop()
        self.profile = core.current_profile()
        self.last = time.monotonic()
        self.applying = False
        definition = Gio.DBusNodeInfo.new_for_xml(XML)
        self.bus.register_object("/runner", definition.interfaces[0], self.method, None, None)
        self.bus.register_object(PATH, definition.interfaces[1], self.method, self.prop, None)
        self.owner = Gio.bus_own_name_on_connection(self.bus, SERVICE, Gio.BusNameOwnerFlags.NONE, None, None)
        GLib.timeout_add_seconds(30, self.idle)

    def idle(self):
        if time.monotonic() - self.last > 115 and not self.applying:
            self.loop.quit()
            return False
        return True

    def prop(self, *args):
        self.last = time.monotonic()
        return GLib.Variant("s", self.profile)

    def reload_profile(self):
        self.profile = core.current_profile()
        self.bus.emit_signal(None, PATH, PROPERTIES, "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", (SERVICE, {"Profile": GLib.Variant("s", self.profile)}, [])))
        return False

    def method(self, bus, sender, path, interface, name, parameters, reply):
        self.last = time.monotonic()
        args = parameters.unpack()
        try:
            if name == "Match":
                results = [(key, title, icon, 100, 0.88, {"subtext": GLib.Variant("s", detail)})
                           for key, title, detail, icon in match(args[0])]
                reply.return_value(GLib.Variant("(a(sssida{sv}))", (results,)))
                return
            if name == "Actions":
                reply.return_value(GLib.Variant("(a(sss))", ([],)))
                return
            if name == "Run":
                self.execute(args[0])
            elif name == "SetFocus":
                set_focus(args[0])
            elif name == "OpenProject":
                location = args[0]
                helper = str(core.HOME / ".local/bin/niebla-projects")
                if not location:
                    core.spawn(helper)
                elif Path(location).is_absolute() and Path(location).is_dir():
                    core.spawn(helper, location)
            elif name == "OpenLink":
                core.spawn(str(core.HOME / ".local/bin/niebla-settings"), "--link")
            elif name == "ApplyProfile":
                self.apply_profile(args[0])
            elif name == "ReloadProfile":
                self.reload_profile()
            reply.return_value(None)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            reply.return_dbus_error(SERVICE + ".Error", str(error))

    def execute(self, action):
        command = core.HOME / ".local/bin"
        if action.startswith("profile:"):
            return self.apply_profile(action.split(":", 1)[1])
        if action == "settings":
            return core.spawn(str(command / "niebla-settings"))
        if action == "clipboard":
            return core.spawn(str(command / "niebla-clipboard"))
        if action == "projects":
            return core.spawn(str(command / "niebla-projects"))
        kind, _, identity = action.partition(":")
        for root in core.project_paths():
            if root_id(root) != identity:
                continue
            if kind == "project":
                return core.spawn(str(command / "niebla-projects"), str(root))
            if kind == "repository":
                return core.spawn("dolphin", str(root))

    def apply_profile(self, key):
        if key not in core.PROFILES:
            raise ValueError("Perfil no reconocido")
        if self.applying:
            return
        self.applying = True

        def worker():
            try:
                label = core.use_profile(key)
                core.spawn("notify-send", "-a", "Niebla", "Perfil " + label)
                GLib.idle_add(self.reload_profile)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                print(str(error), file=sys.stderr)
                core.spawn("notify-send", "-a", "Niebla", "No se pudo completar el cambio de perfil", str(error))
            finally:
                self.applying = False

        Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    service = Service()
    service.loop.run()
