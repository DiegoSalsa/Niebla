import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.mpris as Mpris

RowLayout {
    id: transport
    required property var player
    property bool compact: false
    readonly property bool playing: player?.playbackStatus === Mpris.PlaybackStatus.Playing
    spacing: compact ? 0 : 6

    component TransportButton: Controls.ToolButton {
        id: button
        Layout.preferredWidth: transport.compact ? 24 : 34
        Layout.preferredHeight: transport.compact ? 24 : 32
        padding: transport.compact ? 5 : 8
        display: Controls.AbstractButton.IconOnly
        Accessible.name: text
        hoverEnabled: true
        PlasmaCore.ToolTipArea {
            id: help
            anchors.fill: parent
            location: Plasmoid.location
            mainText: button.text
        }
        contentItem: Kirigami.Icon {
            source: button.icon.name
            isMask: true
            color: button.enabled ? "#f9f1ff" : "#91849e"
        }
        background: Rectangle {
            radius: 8
            color: button.down ? "#6b5792" : help.containsMouse || button.activeFocus ? "#564873" : "transparent"
        }
    }

    TransportButton {
        visible: !transport.compact
        text: qsTr("Anterior")
        icon.name: "media-skip-backward-symbolic"
        enabled: transport.player?.canGoPrevious ?? false
        onClicked: transport.player?.Previous()
    }

    TransportButton {
        text: transport.playing ? qsTr("Pausar") : qsTr("Reproducir")
        icon.name: transport.playing ? "media-playback-pause-symbolic" : "media-playback-start-symbolic"
        enabled: transport.playing ? (transport.player?.canPause ?? false) : (transport.player?.canPlay ?? false)
        onClicked: {
            if (transport.playing)
                transport.player?.Pause();
            else
                transport.player?.Play();
        }
    }

    TransportButton {
        text: qsTr("Siguiente")
        icon.name: "media-skip-forward-symbolic"
        enabled: transport.player?.canGoNext ?? false
        onClicked: transport.player?.Next()
    }
}
