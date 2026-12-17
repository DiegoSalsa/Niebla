import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Effects
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: widget
    preferredRepresentation: fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    Layout.minimumWidth: 320
    Layout.minimumHeight: 150
    Layout.preferredWidth: 422
    Layout.preferredHeight: 246

    readonly property var player: players.currentPlayer
    readonly property bool playing: Plasmoid.configuration.Enabled && player?.playbackStatus === Mpris.PlaybackStatus.Playing
    readonly property bool expandedCard: Plasmoid.configuration.Expanded
    readonly property bool spotify: ["swiftify", "materialfy"].includes((player?.desktopEntry ?? "").toLowerCase())
    readonly property double duration: player?.length ?? 0
    readonly property int position: Math.round((player?.position ?? 0) / 1000)
    property double lastPositionChange: 0
    property double timePosition: 0

    function formatTime(ms) {
        const seconds = Math.max(0, Math.floor(ms / 1000));
        const tail = seconds % 60;
        return Math.floor(seconds / 60) + ":" + (tail < 10 ? "0" : "") + tail;
    }
    function estimatedPosition() {
        const elapsed = lastPositionChange ? Date.now() - lastPositionChange : 0;
        return Math.min(Math.max(0, duration / 1000), position + Math.min(1000, elapsed));
    }
    function bridge(method, args) {
        DBus.SessionBus.asyncCall({
            service: "org.niebla.Media", path: "/org/niebla/Media",
            iface: "org.niebla.Media", member: method, arguments: args
        }, function() {}, function() {});
    }
    function keepBridge() {
        const app = (player?.desktopEntry ?? "").toLowerCase();
        const target = spotify ? app : String(player?.kdePid || 0);
        bridge("Tick", [target]);
    }
    onPositionChanged: {
        lastPositionChange = Date.now();
        timePosition = estimatedPosition();
    }
    onPlayerChanged: {
        lastPositionChange = Date.now();
        timePosition = estimatedPosition();
        if (playing)
            keepBridge();
    }
    onPlayingChanged: {
        if (playing)
            keepBridge();
        else if (monitor.registered)
            bridge("Release", []);
    }

    DBus.DBusServiceWatcher {
        id: monitor
        watchedService: "org.niebla.Media"
    }
    Mpris.Mpris2Model { id: players }
    Timer {
        interval: 2300
        repeat: true
        running: widget.visible && widget.playing
        onTriggered: widget.keepBridge()
    }
    Timer {
        interval: 800
        repeat: true
        running: widget.visible && widget.playing && widget.duration > 0
        onTriggered: widget.player?.updatePosition()
    }
    Timer {
        interval: 125
        repeat: true
        running: widget.visible && widget.playing && widget.duration > 0
        onTriggered: widget.timePosition = widget.estimatedPosition()
    }

    fullRepresentation: Item {
        Loader {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: Math.min(parent.height, widget.expandedCard ? 238 : 149)
            Behavior on height {
                NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
            }
            active: widget.playing
            sourceComponent: musicCard
        }
    }

    Component {
        id: musicCard
        Item {
            id: surface
            clip: true
            property color ink: "#f8f3ff"
            readonly property color coverHue: palette.palette.length ? palette.dominant : "#6d5990"
            readonly property color accent: Qt.tint("#f4e3ff", Qt.rgba(coverHue.r, coverHue.g, coverHue.b, 0.39))

            DBus.Properties {
                id: visuals
                service: "org.niebla.Media"
                path: "/org/niebla/Media"
                iface: "org.niebla.Media"
            }
            readonly property var spectrum: visuals.properties.Bands ?? []
            readonly property bool spectrumLive: visuals.properties.SpectrumActive ?? false
            readonly property string artworkSource: {
                const original = String(widget.player?.artUrl ?? "");
                try {
                    const cached = JSON.parse(visuals.properties.Cover || "{}");
                    return cached.url === original ? cached.local : original;
                } catch (error) {
                    return original;
                }
            }
            readonly property var lyrics: {
                try {
                    const payload = JSON.parse(visuals.properties.Lyrics || "{}");
                    return payload.title === widget.player?.track && payload.album === (widget.player?.album ?? "")
                        ? (payload.lines || []) : [];
                } catch (error) {
                    return [];
                }
            }
            readonly property int activeLyric: {
                const seconds = widget.timePosition / 1000;
                let first = 0;
                let last = lyrics.length;
                while (first < last) {
                    const index = Math.floor((first + last) / 2);
                    if (lyrics[index][0] <= seconds)
                        first = index + 1;
                    else
                        last = index;
                }
                return first && seconds <= lyrics[first - 1][1] ? first - 1 : -1;
            }

            Rectangle {
                id: cardMask
                anchors.fill: parent
                radius: 25
                visible: false
                layer.enabled: true
            }
            Item {
                anchors.fill: parent
                layer.enabled: true
                layer.effect: MultiEffect { maskEnabled: true; maskSource: cardMask }
                Rectangle {
                    anchors.fill: parent
                    color: "#d41a1428"
                }
                Image {
                    anchors.fill: parent
                    source: surface.artworkSource
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    sourceSize: Qt.size(150, 150)
                    opacity: 0.58
                    layer.enabled: status === Image.Ready
                    layer.effect: MultiEffect {
                        blurEnabled: true
                        blur: 1.0
                        blurMax: 54
                        autoPaddingEnabled: false
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop {
                            position: 0
                            color: Qt.tint("#a4191028", Qt.rgba(surface.coverHue.r, surface.coverHue.g, surface.coverHue.b, 0.27))
                        }
                        GradientStop { position: 1; color: "#e3141020" }
                    }
                }
            }
            Rectangle {
                anchors.fill: parent
                radius: 25
                color: "transparent"
                border.color: Qt.rgba(surface.accent.r, surface.accent.g, surface.accent.b, 0.35)
            }

            Item {
                id: artwork
                x: 13; y: 13
                width: surface.width >= 380 ? 122 : 104
                height: width
                Rectangle {
                    id: artMask
                    anchors.fill: parent
                    radius: 15
                    visible: false
                    layer.enabled: true
                }
                Rectangle {
                    anchors.fill: parent
                    radius: 15
                    color: "#3e3150"
                    layer.enabled: cover.status === Image.Ready
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: artMask }
                    Image {
                        id: cover
                        anchors.fill: parent
                        source: surface.artworkSource
                        asynchronous: true
                        fillMode: Image.PreserveAspectCrop
                        sourceSize: Qt.size(320, 320)
                    }
                    Kirigami.Icon {
                        anchors.centerIn: parent
                        width: 32; height: 32
                        visible: cover.status !== Image.Ready
                        source: "audio-x-generic-symbolic"
                        isMask: true
                        color: surface.accent
                    }
                }
            }
            Kirigami.ImageColors {
                id: palette
                source: cover.status === Image.Ready ? cover : null
            }
            TransportButton {
                anchors.right: parent.right
                anchors.rightMargin: 9
                anchors.top: parent.top
                anchors.topMargin: 8
                symbol: widget.expandedCard ? "collapse-all-symbolic" : "expand-all-symbolic"
                text: widget.expandedCard ? qsTr("Vista compacta") : qsTr("Vista expandida")
                ink: surface.ink
                onClicked: Plasmoid.configuration.Expanded = !widget.expandedCard
            }
            ColumnLayout {
                x: artwork.x + artwork.width + 15
                y: 14
                width: surface.width - x - 13
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    Layout.rightMargin: 29
                    text: widget.player?.track || widget.player?.identity || qsTr("Música")
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    color: surface.ink
                    font.pixelSize: 19
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    Layout.rightMargin: 19
                    text: widget.player?.artist ?? ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: "#d9cfe4"
                    font.pixelSize: 12
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    spacing: 8
                    Text { text: widget.formatTime(widget.timePosition); color: "#e8deef"; font.pixelSize: 10 }
                    Controls.Slider {
                        id: progress
                        Layout.fillWidth: true
                        Layout.preferredHeight: 21
                        from: 0
                        to: Math.max(1, widget.duration)
                        enabled: widget.duration > 0 && (widget.player?.canSeek ?? false)
                        Accessible.name: qsTr("Posición de reproducción")
                        property real requested: 0
                        onMoved: {
                            requested = value;
                            delayedSeek.restart();
                        }
                        Timer {
                            id: delayedSeek
                            interval: 115
                            onTriggered: {
                                if (widget.player?.canSeek)
                                    widget.player.position = Math.round(progress.requested);
                            }
                        }
                        Binding on value {
                            when: !progress.pressed && !delayedSeek.running
                            restoreMode: Binding.RestoreNone
                            value: widget.timePosition * 1000
                        }
                        background: Rectangle {
                            x: progress.leftPadding
                            y: (progress.height - height) / 2
                            width: progress.availableWidth
                            height: 3
                            radius: 1.5
                            color: "#4dcfc0dc"
                            Rectangle {
                                width: parent.width * progress.visualPosition
                                height: 3
                                radius: 1.5
                                color: surface.accent
                            }
                        }
                        handle: Rectangle {
                            x: progress.leftPadding + (progress.availableWidth - width) * progress.visualPosition
                            y: (progress.height - height) / 2
                            width: 8; height: 8; radius: 4
                            color: surface.accent
                            visible: progress.hovered || progress.pressed || progress.activeFocus
                        }
                    }
                    Text { text: widget.formatTime(widget.duration / 1000); color: "#e8deef"; font.pixelSize: 10 }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 5
                    TransportButton {
                        symbol: "media-skip-backward-symbolic"; text: qsTr("Anterior")
                        enabled: widget.player?.canGoPrevious ?? false
                        onClicked: widget.player?.Previous()
                    }
                    TransportButton {
                        primary: true; accent: surface.accent
                        symbol: "media-playback-pause-symbolic"; text: qsTr("Pausar")
                        enabled: widget.player?.canPause ?? false
                        onClicked: widget.player?.Pause()
                    }
                    TransportButton {
                        symbol: "media-skip-forward-symbolic"; text: qsTr("Siguiente")
                        enabled: widget.player?.canGoNext ?? false
                        onClicked: widget.player?.Next()
                    }
                    Item { Layout.fillWidth: true }
                    TransportButton {
                        visible: widget.player?.canRaise ?? false
                        symbol: widget.spotify ? "network-connect-symbolic" : "window"
                        text: widget.spotify ? qsTr("Dispositivos en el reproductor") : qsTr("Abrir reproductor")
                        onClicked: widget.player?.Raise()
                    }
                }
                Row {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 15
                    spacing: 3
                    visible: surface.spectrumLive
                    Repeater {
                        model: 14
                        Item {
                            required property int index
                            width: 4; height: 15
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width
                                height: 2 + 13 * Math.sqrt((surface.spectrum[parent.index] || 0) / 100)
                                radius: width / 2
                                color: surface.accent
                                opacity: 0.7 + 0.3 * height / 15
                                Behavior on height { NumberAnimation { duration: 62 } }
                            }
                        }
                    }
                }
            }
            Rectangle {
                x: 14; y: 149
                width: parent.width - 28
                height: 1
                visible: widget.expandedCard
                color: "#4bbfb0d5"
            }
            ColumnLayout {
                x: 16; y: 160
                width: parent.width - 32
                spacing: 5
                visible: widget.expandedCard
                Text {
                    Layout.fillWidth: true
                    text: widget.player?.album ?? ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: "#cec0e1"; font.pixelSize: 11
                }
                Text {
                    Layout.fillWidth: true
                    visible: surface.lyrics.length > 0
                    text: surface.activeLyric >= 0 ? surface.lyrics[surface.activeLyric][2] : "♪"
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: surface.accent
                    font.pixelSize: 15; font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    visible: surface.lyrics.length > 0 && surface.activeLyric + 1 < surface.lyrics.length
                    text: visible ? surface.lyrics[surface.activeLyric + 1][2] : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: "#b6a8ca"; font.pixelSize: 12
                }
                Controls.Button {
                    visible: widget.spotify && surface.lyrics.length === 0
                    enabled: visuals.properties.LyricsState !== "loading"
                    text: !enabled ? qsTr("Buscando en LRCLIB…")
                        : visuals.properties.LyricsState === "unavailable" ? qsTr("Sin letra sincronizada · Reintentar")
                        : qsTr("Buscar letra en LRCLIB")
                    onClicked: {
                        widget.bridge("FindLyrics", []);
                    }
                }
            }
        }
    }
}
