// SPDX-License-Identifier: MIT
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

QtObject {
    property bool pauseOnBattery: false

    // UPower distinguishes an internal battery (2) from a UPS (3).
    readonly property bool hasBattery: displayDevice.properties.IsPresent === true
        && displayDevice.properties.Type === 2
    readonly property bool paused: pauseOnBattery && hasBattery && power.properties.OnBattery === true

    readonly property DBus.Properties displayDevice: DBus.Properties {
        busType: DBus.BusType.System
        service: "org.freedesktop.UPower"
        path: "/org/freedesktop/UPower/devices/DisplayDevice"
        iface: "org.freedesktop.UPower.Device"
    }

    readonly property DBus.Properties power: DBus.Properties {
        busType: DBus.BusType.System
        service: "org.freedesktop.UPower"
        path: "/org/freedesktop/UPower"
        iface: "org.freedesktop.UPower"
    }
}
