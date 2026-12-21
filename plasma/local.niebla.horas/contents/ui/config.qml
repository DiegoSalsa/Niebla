import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.plasma.workspace.dbus as DBus

ColumnLayout {
    id: form
    property string cfg_Schedule: "solar"
    property real cfg_Latitude: -33.45
    property real cfg_Longitude: -70.67
    property alias cfg_PauseOnBattery: battery.checked
    property alias cfg_PauseWhenCovered: maxWindow.checked
    property string cfg_AtmosphereMode: "auto"
    property alias cfg_ShowSkyLife: skyLife.checked

    readonly property bool hasBattery: batteryDevice.properties.IsPresent === true && batteryDevice.properties.Type === 2
    DBus.Properties {
        id: batteryDevice
        busType: DBus.BusType.System
        service: "org.freedesktop.UPower"
        path: "/org/freedesktop/UPower/devices/DisplayDevice"
        iface: "org.freedesktop.UPower.Device"
    }

    Controls.Label { text: qsTr("Horario de iluminación") }
    Controls.ComboBox {
        id: cycle
        Layout.fillWidth: true
        textRole: "label"
        valueRole: "value"
        model: [
            {label: qsTr("Salida y puesta del sol"), value: "solar"},
            {label: qsTr("Horario local fijo"), value: "clock"},
            {label: qsTr("Amanecer"), value: "dawn"},
            {label: qsTr("Día"), value: "day"},
            {label: qsTr("Atardecer"), value: "dusk"},
            {label: qsTr("Noche"), value: "night"}
        ]
        currentIndex: Math.max(0, indexOfValue(form.cfg_Schedule))
        onActivated: form.cfg_Schedule = currentValue
    }
    RowLayout {
        visible: cycle.currentValue === "solar"
        Controls.Label { text: qsTr("Latitud / longitud") }
        Controls.TextField {
            text: Number(form.cfg_Latitude).toFixed(2)
            validator: DoubleValidator { bottom: -89; top: 89; decimals: 4; locale: "C" }
            onEditingFinished: { if (acceptableInput) form.cfg_Latitude = Number(text); }
        }
        Controls.TextField {
            text: Number(form.cfg_Longitude).toFixed(2)
            validator: DoubleValidator { bottom: -180; top: 180; decimals: 4; locale: "C" }
            onEditingFinished: { if (acceptableInput) form.cfg_Longitude = Number(text); }
        }
    }
    Controls.Label { text: qsTr("Atmósfera") }
    Controls.ComboBox {
        Layout.fillWidth: true
        textRole: "label"; valueRole: "value"
        model: [
            {label: qsTr("Automática"), value: "auto"},
            {label: qsTr("Seca"), value: "clear"},
            {label: qsTr("Vista previa de lluvia"), value: "rain"},
            {label: qsTr("Vista previa de niebla"), value: "fog"},
            {label: qsTr("Apagada"), value: "off"}
        ]
        currentIndex: Math.max(0, indexOfValue(form.cfg_AtmosphereMode))
        onActivated: form.cfg_AtmosphereMode = currentValue
    }
    Controls.CheckBox { id: skyLife; text: qsTr("Aves diurnas y estrellas fugaces nocturnas") }
    Controls.CheckBox {
        id: battery
        visible: form.hasBattery
        text: qsTr("Pausar las animaciones con batería")
    }
    Controls.CheckBox { id: maxWindow; text: qsTr("Pausar las animaciones con una ventana maximizada") }
}
