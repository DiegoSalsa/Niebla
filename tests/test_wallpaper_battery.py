import os
from pathlib import Path
import subprocess
import sys
import unittest


class WallpaperBatteryTest(unittest.TestCase):
    def test_pause_tracks_internal_battery_and_mains_power(self):
        result = subprocess.run(
            ["dbus-run-session", "--", sys.executable, __file__],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def verify_wallpaper():
    # The fake UPower service and QML client share a private bus.
    os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from gi.repository import Gio, GLib
    from PySide6.QtCore import QObject, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtTest import QTest

    app = QGuiApplication([])
    connection = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    service = "org.freedesktop.UPower"
    power_path = "/org/freedesktop/UPower"
    display_path = power_path + "/devices/DisplayDevice"
    display_iface = service + ".Device"
    definitions = {
        power_path: (service, {"OnBattery": GLib.Variant("b", True)}),
        display_path: (display_iface, {"IsPresent": GLib.Variant("b", False), "Type": GLib.Variant("u", 0)}),
    }
    for path, (interface, properties) in definitions.items():
        fields = "".join(
            f'<property name="{key}" type="{value.get_type_string()}" access="read"/>'
            for key, value in properties.items()
        )
        node = Gio.DBusNodeInfo.new_for_xml(f'<node><interface name="{interface}">{fields}</interface></node>')
        connection.register_object(
            path, node.interfaces[0], None,
            lambda _connection, _sender, path, _interface, key: definitions[path][1][key], None,
        )
    connection.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
        GLib.Variant("(su)", (service, 0)), None, Gio.DBusCallFlags.NONE, 1000, None,
    )

    ui = Path(__file__).resolve().parents[1] / "plasma/local.niebla.horas/contents/ui"
    engine = QQmlApplicationEngine()
    engine.load(QUrl.fromLocalFile(str(ui / "BatteryStatus.qml")))
    engine.load(QUrl.fromLocalFile(str(ui / "config.qml")))
    status, config = engine.rootObjects()
    battery_checkbox = next(
        child for child in config.findChildren(QObject)
        if child.property("text") == "Pausar las animaciones con batería"
    )

    def update(path, **properties):
        interface, values = definitions[path]
        values.update(properties)
        connection.emit_signal(
            None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged",
            GLib.Variant("(sa{sv}as)", (interface, properties, [])),
        )

    def check(scenario, has_battery, paused):
        QTest.qWait(150)
        assert status.property("hasBattery") is has_battery, scenario
        assert status.property("paused") is paused, scenario
        assert battery_checkbox.property("visible") is has_battery, scenario
        print(scenario)

    status.setProperty("pauseOnBattery", True)
    check("Desktop without a battery", False, False)
    update(display_path, IsPresent=GLib.Variant("b", True), Type=GLib.Variant("u", 3))
    check("Desktop running on a UPS", False, False)
    update(power_path, OnBattery=GLib.Variant("b", False))
    update(display_path, Type=GLib.Variant("u", 2))
    check("Notebook connected to mains", True, False)
    update(power_path, OnBattery=GLib.Variant("b", True))
    check("Notebook disconnected from mains", True, True)
    status.setProperty("pauseOnBattery", False)
    check("Notebook with battery pause disabled", True, False)
    status.setProperty("pauseOnBattery", True)
    check("Notebook with battery pause re-enabled", True, True)
    update(power_path, OnBattery=GLib.Variant("b", False))
    check("Notebook reconnected to mains", True, False)
    update(power_path, OnBattery=GLib.Variant("b", True))
    update(display_path, IsPresent=GLib.Variant("b", False))
    check("Internal battery removed", False, False)


if __name__ == "__main__":
    verify_wallpaper()
