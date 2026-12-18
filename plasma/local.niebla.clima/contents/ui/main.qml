// SPDX-License-Identifier: MIT
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: weather
    switchWidth: 380
    switchHeight: 280
    readonly property var sample: {
        try { return JSON.parse(source.properties.Forecast || "{}"); }
        catch (error) { return {}; }
    }
    readonly property bool ready: sample.status === "ready"
    readonly property string phase: {
        try { return JSON.parse(source.properties.Ambient || "{}").phase || "night"; }
        catch (error) { return "night"; }
    }
    readonly property bool night: phase === "night"
    readonly property color accent: ({dawn:"#f6c4bb",day:"#a9dad9",dusk:"#e2b4ee",night:"#bdb3fe"})[phase] || "#bdb3fe"

    function skyCode(code) {
        if (code >= 95) return "storm";
        if ((code >= 70 && code <= 79) || code === 85 || code === 86) return "snow";
        if (code >= 51 && code <= 57) return "drizzle";
        if (code >= 61) return "rain";
        if (code === 45 || code === 48) return "fog";
        if (code === 3) return "overcast";
        if (code === 1 || code === 2) return "clouds";
        return "clear";
    }
    function weatherIcon(code, afterDark) {
        const name = skyCode(code);
        return ({storm: "weather-storm", snow: "weather-snow", rain: "weather-showers",
                 drizzle: "weather-showers", fog: "weather-fog", overcast: "weather-overcast"})[name]
                || (name === "clouds" ? (afterDark ? "weather-clouds-night" : "weather-few-clouds")
                                      : (afterDark ? "weather-clear-night" : "weather-clear"));
    }
    function forecastLabel(code) {
        return ({storm: qsTr("Tormenta"), snow: qsTr("Nieve"), rain: qsTr("Lluvia"), drizzle: qsTr("Llovizna"), fog: qsTr("Niebla"),
                 overcast: qsTr("Cubierto"), clouds: qsTr("Parcialmente nublado"), clear: qsTr("Despejado")})[skyCode(code)];
    }
    function refresh() {
        DBus.SessionBus.asyncCall({service: "org.niebla.Sistema", path: "/org/niebla/Sistema",
            iface: "org.niebla.Sistema", member: "Weather", arguments: []}, function() {}, function() {});
    }

    DBus.Properties { id: source; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
    Timer { interval: 18000; repeat: true; running: weather.visible || weather.expanded; triggeredOnStart: true; onTriggered: weather.refresh() }
    onExpandedChanged: function() { if (weather.expanded) weather.refresh(); }

    compactRepresentation: Controls.AbstractButton {
        id: compact
        implicitWidth: weather.ready ? 52 : 28
        implicitHeight: 30
        text: weather.ready ? weather.sample.city + " · " + weather.sample.temperature + " °C" : qsTr("Clima")
        background: Item {}
        contentItem: RowLayout {
            spacing: 3
            Kirigami.Icon {
                Layout.preferredWidth: 17; Layout.preferredHeight: 17
                source: weather.ready ? weather.weatherIcon(weather.sample.code, weather.night) + "-symbolic" : "weather-few-clouds-symbolic"
                isMask: true; color: weather.accent
            }
            Text { visible: weather.ready; text: weather.ready ? weather.sample.temperature + "°" : ""; color: "#f3eafa"; font.pixelSize: 12; font.weight: Font.DemiBold }
        }
        onClicked: weather.expanded = !weather.expanded
    }

    fullRepresentation: ColumnLayout {
        Layout.minimumWidth: 290; Layout.preferredWidth: 330
        Layout.minimumHeight: 192; Layout.preferredHeight: 230; Layout.maximumHeight: 245
        spacing: 8
        RowLayout {
            Layout.fillWidth: true; Layout.margins: 12
            Kirigami.Icon {
                Layout.preferredWidth: 40; Layout.preferredHeight: 40
                source: weather.ready ? weather.weatherIcon(weather.sample.code, weather.night) + "-symbolic" : "weather-few-clouds-symbolic"
                isMask: true; color: weather.accent
            }
            ColumnLayout {
                Layout.fillWidth: true
                Text { text: weather.sample.city || qsTr("Clima local"); color: "#f8edff"; font.pixelSize: 20; font.weight: Font.DemiBold }
                Text {
                    color: "#d3c3e6"
                    text: weather.ready ? weather.forecastLabel(weather.sample.code)
                        : weather.sample.status === "offline" ? qsTr("Pronóstico temporalmente no disponible")
                        : weather.sample.status === "disabled" ? qsTr("Pronóstico desactivado") : qsTr("Cargando pronóstico…")
                }
            }
            Text { visible: weather.ready; text: weather.ready ? weather.sample.temperature + "°" : ""; color: weather.accent; font.pixelSize: 31 }
        }
        Repeater {
            model: weather.ready ? weather.sample.days : []
            delegate: Rectangle {
                required property var modelData
                required property int index
                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                implicitHeight: 31; radius: 8; color: "#34304768"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 7
                    Text {
                        Layout.fillWidth: true; color: "#eee3fa"
                        text: index === 0 ? qsTr("Hoy") : new Date(modelData.date + "T12:00:00").toLocaleDateString(Qt.locale("es_CL"), "ddd")
                    }
                    Kirigami.Icon { Layout.preferredWidth: 14; Layout.preferredHeight: 14; source: weather.weatherIcon(modelData.code, false) + "-symbolic"; isMask: true; color: weather.accent }
                    Text { text: modelData.low + "° / " + modelData.high + "°"; color: "#eee3fa" }
                    Text { text: modelData.probability + " %"; color: "#c9b3e1"; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 40 }
                }
            }
        }
        Text { Layout.alignment: Qt.AlignRight; Layout.rightMargin: 12; text: weather.sample.stale ? qsTr("Open‑Meteo · última actualización") : "Open‑Meteo"; color: "#b6a7cc"; font.pixelSize: 10; visible: weather.ready }
        Item { Layout.fillHeight: true }
    }
}
