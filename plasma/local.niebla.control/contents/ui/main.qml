import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PC
import org.kde.notificationmanager as Notifications
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: control
    switchWidth: 440; switchHeight: 645
    readonly property var state: decode(status.properties.State)
    readonly property var media: players.currentPlayer
    readonly property string visualProfile: profileState.properties.Profile || "cotidiano"
    readonly property string ambient: decode(status.properties.Ambient).phase || "night"
    readonly property color accent: ({dawn:"#e3aaa8",day:"#9dcce3",dusk:"#ce9ade",night:"#bb97ec"})[ambient] || "#bb97ec"
    readonly property color ink: "#f6edfd"
    readonly property color dim: "#cdbce0"
    readonly property color surface: "#602a213b"
    readonly property var energyNames: ({
        "power-saver": qsTr("Ahorro"), "balanced": qsTr("Equilibrado"), "performance": qsTr("Rendimiento")
    })
    readonly property var visualProfiles: [
        {id: "desarrollo", label: qsTr("Desarrollo")}, {id: "cotidiano", label: qsTr("Cotidiano")},
        {id: "concentracion", label: qsTr("Concentración")}, {id: "ahorro", label: qsTr("Ahorro")}
    ]
    function decode(value) {
        try { return JSON.parse(value || "{}"); }
        catch (error) { return {}; }
    }
    function call(service, path, member, args) {
        DBus.SessionBus.asyncCall({service: service, path: path, iface: service, member: member, arguments: args},
                                  function() {}, function() {});
    }
    function request(method, args) { call("org.niebla.Sistema", "/org/niebla/Sistema", method, args); }
    function apply(name, value) { request("Apply", [name, String(value)]); }
    function chooseProfile(id) { call("org.niebla.Spotlight", "/org/niebla/Spotlight", "ApplyProfile", [id]); }

    Timer { interval: 6500; repeat: true; running: control.expanded; triggeredOnStart: true; onTriggered: control.request("Lease", []) }
    DBus.Properties { id: status; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
    DBus.Properties { id: profileState; service: "org.niebla.Spotlight"; path: "/org/niebla/Spotlight"; iface: "org.niebla.Spotlight" }
    Notifications.Settings { id: settings; Component.onCompleted: load() }
    Mpris.Mpris2Model { id: players }

    compactRepresentation: PC.ToolButton {
        icon.name: "configure-symbolic"
        text: qsTr("Centro de control")
        display: Controls.AbstractButton.IconOnly
        onClicked: control.expanded = !control.expanded
    }

    fullRepresentation: Item {
        id: pane
        Layout.minimumWidth: 392; Layout.preferredWidth: 438
        Layout.minimumHeight: 620; Layout.preferredHeight: 637
        readonly property bool silent: settings.notificationsInhibitedUntil > new Date()
        opacity: control.expanded ? 1 : 0
        transform: Translate { y: control.expanded ? 0 : -6; Behavior on y { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } } }
        Behavior on opacity { NumberAnimation { duration: 170; easing.type: Easing.OutCubic } }

        Flickable {
            anchors.fill: parent
            contentHeight: body.height + 24
            clip: true
            interactive: contentHeight > height
            Controls.ScrollBar.vertical: Controls.ScrollBar {
                policy: Controls.ScrollBar.AsNeeded
            }
            ColumnLayout {
                id: body
                x: 13; y: 12; width: pane.width - 26
                spacing: 9
                RowLayout {
                    Layout.fillWidth: true; Layout.bottomMargin: 3
                    Text { text: qsTr("Centro de control"); color: control.ink; font.pixelSize: 23; font.weight: Font.DemiBold }
                    Item { Layout.fillWidth: true }
                    RowLayout {
                        visible: control.state.hasBattery === true
                        Kirigami.Icon {
                            Layout.preferredWidth: 20; Layout.preferredHeight: 20
                            source: control.state.onBattery ? "battery-symbolic" : "battery-charging-symbolic"
                            isMask: true; color: "#d4b3fc"
                        }
                        ColumnLayout {
                            spacing: 0
                            Text { text: (control.state.battery ?? "—") + " %"; color: control.ink; font.pixelSize: 13; font.weight: Font.DemiBold }
                            Text {
                                text: control.state.onBattery ? qsTr("En batería")
                                      : control.state.charging ? qsTr("Cargando") : qsTr("Conectado")
                                color: control.dim; font.pixelSize: 10
                            }
                        }
                    }
                }
                Loader {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 74
                    active: control.expanded
                    sourceComponent: HardwareMonitoring {}
                }
                Loader {
                    Layout.fillWidth: true
                    active: control.expanded
                    sourceComponent: Tile {
                        readonly property var linkState: control.decode(linkStatus.properties.State)
                        symbol: "network-workgroup-symbolic"
                        text: qsTr("Niebla Link")
                        checkable: false
                        checked: !!linkState.id
                        caption: !checked ? qsTr("Desactivado")
                                 : linkState.remote?.peer || linkState.remoteCodex?.peer ? qsTr("Niebla Remote conectado")
                                 : !linkState.discovery ? qsTr("Descubrimiento no disponible")
                                 : qsTr("%1 en la red").arg((linkState.devices || []).filter(device => device.available).length)
                        onClicked: {
                            control.expanded = false;
                            control.call("org.niebla.Spotlight", "/org/niebla/Spotlight", "OpenLink", []);
                        }
                        DBus.Properties {
                            id: linkStatus
                            service: "org.niebla.Link"
                            path: "/org/niebla/Link"
                            iface: "org.niebla.Link"
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true; columns: 2
                    columnSpacing: 8; rowSpacing: 8
                    Tile {
                        Layout.fillWidth: true; symbol: "network-wireless-symbolic"; text: qsTr("Wi-Fi")
                        checked: control.state.wifi === true; enabled: control.state.wifi != null
                        caption: checked ? qsTr("Activado") : qsTr("Desactivado")
                        onClicked: control.apply("wifi", checked ? 1 : 0)
                    }
                    Tile {
                        Layout.fillWidth: true; symbol: "bluetooth-symbolic"; text: qsTr("Bluetooth")
                        checked: control.state.bluetooth === true; enabled: control.state.bluetooth != null
                        caption: checked ? qsTr("Activado") : qsTr("Desactivado")
                        onClicked: control.apply("bluetooth", checked ? 1 : 0)
                    }
                    Tile {
                        Layout.fillWidth: true; symbol: "weather-clear-night-symbolic"; text: qsTr("Luz nocturna")
                        checked: control.state.night === true; enabled: control.state.night != null
                        caption: control.state.nightRunning ? qsTr("En uso") : checked ? qsTr("Programada") : qsTr("Desactivada")
                        onClicked: control.apply("night", checked ? 1 : 0)
                    }
                    Tile {
                        Layout.fillWidth: true; symbol: "notifications-disabled-symbolic"; text: qsTr("No molestar")
                        checked: pane.silent; caption: checked ? qsTr("Activado") : qsTr("Silenciar una hora")
                        onClicked: {
                            settings.notificationsInhibitedUntil = checked ? new Date(Date.now() + 3600000) : new Date(0);
                            settings.save();
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Meter {
                        id: audio; Layout.fillWidth: true; description: qsTr("Volumen"); tint: control.accent
                        symbol: control.state.muted ? "audio-volume-muted-symbolic" : "audio-volume-high-symbolic"
                        softMuted: !!control.state.muted; enabled: control.state.volume != null
                        value: control.state.volume ?? 0
                        onMoved: audioCommit.restart()
                        Timer { id: audioCommit; interval: 100; onTriggered: control.apply("volume", Math.round(audio.value)) }
                    }
                    PC.ToolButton {
                        icon.name: control.state.muted ? "audio-volume-high-symbolic" : "audio-volume-muted-symbolic"
                        text: control.state.muted ? qsTr("Activar sonido") : qsTr("Silenciar")
                        display: Controls.AbstractButton.IconOnly; enabled: control.state.volume != null
                        onClicked: control.apply("mute", control.state.muted ? 0 : 1)
                    }
                }
                Meter {
                    id: light; Layout.fillWidth: true; description: qsTr("Brillo")
                    symbol: "display-brightness-symbolic"; tint: "#b7a7f1"
                    from: 1; value: control.state.light ?? 1; enabled: control.state.light != null
                    onMoved: lightCommit.restart()
                    Timer { id: lightCommit; interval: 100; onTriggered: control.apply("brightness", Math.round(light.value)) }
                }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 73; radius: 15
                    color: control.surface; border.color: "#425d4d73"
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 9; spacing: 9
                        Rectangle {
                            Layout.preferredWidth: 51; Layout.preferredHeight: 51; radius: 10; color: "#5b416b"
                            Kirigami.Icon { anchors.centerIn: parent; width: 22; height: 22; source: "audio-x-generic-symbolic"; visible: album.status !== Image.Ready }
                            Image {
                                id: album; anchors.fill: parent; anchors.margins: 2
                                source: control.media?.artUrl ?? ""; sourceSize: Qt.size(112, 112)
                                fillMode: Image.PreserveAspectCrop; asynchronous: true
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 3
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: control.media?.track || qsTr("Multimedia"); color: control.ink; font.weight: Font.DemiBold; font.pixelSize: 13
                            }
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: control.media?.artist || ""; visible: !!text; color: control.dim; font.pixelSize: 11
                            }
                        }
                        PC.ToolButton {
                            icon.name: "media-skip-backward-symbolic"; text: qsTr("Anterior"); display: Controls.AbstractButton.IconOnly
                            enabled: control.media?.canGoPrevious ?? false; onClicked: control.media?.Previous()
                        }
                        PC.ToolButton {
                            icon.name: control.media?.playbackStatus === Mpris.PlaybackStatus.Playing ? "media-playback-pause-symbolic" : "media-playback-start-symbolic"
                            text: qsTr("Reproducir o pausar"); display: Controls.AbstractButton.IconOnly
                            enabled: !!control.media; onClicked: control.media?.PlayPause()
                        }
                        PC.ToolButton {
                            icon.name: "media-skip-forward-symbolic"; text: qsTr("Siguiente"); display: Controls.AbstractButton.IconOnly
                            enabled: control.media?.canGoNext ?? false; onClicked: control.media?.Next()
                        }
                    }
                }
                Text { text: qsTr("Energía"); color: control.dim; font.weight: Font.DemiBold; font.pixelSize: 11 }
                Segments {
                    Layout.fillWidth: true
                    model: (control.state.profiles || []).map(id => ({id: id, label: control.energyNames[id] || id}))
                    current: control.state.profile || ""
                    onSelected: id => control.apply("profile", id)
                }
                Text { text: qsTr("Perfil Niebla"); color: control.dim; font.weight: Font.DemiBold; font.pixelSize: 11 }
                Segments {
                    Layout.fillWidth: true; model: control.visualProfiles; current: control.visualProfile
                    onSelected: id => control.chooseProfile(id)
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; text: qsTr("Temporizador"); color: control.dim; font.pixelSize: 12 }
                    PC.Button { text: "5 min"; onClicked: control.request("Timer", ["5"]) }
                    PC.Button { text: "25 min"; onClicked: control.request("Timer", ["25"]) }
                    PC.ToolButton {
                        visible: (control.state.timerEnd ?? 0) > 0; icon.name: "process-stop-symbolic"
                        text: qsTr("Cancelar temporizador"); display: Controls.AbstractButton.IconOnly
                        onClicked: control.request("Timer", ["0"])
                    }
                }
            }
        }
    }
}
