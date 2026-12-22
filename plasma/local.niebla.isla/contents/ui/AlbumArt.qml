import QtQuick
import org.kde.kirigami as Kirigami

Rectangle {
    id: art
    property url source
    radius: 6
    color: "#553e70"

    Kirigami.Icon {
        anchors.centerIn: parent
        width: art.width * 0.65
        height: width
        visible: cover.status !== Image.Ready
        source: "audio-x-generic-symbolic"
        color: "#eee0ff"
        isMask: true
    }

    Image {
        id: cover
        anchors.fill: parent
        visible: status === Image.Ready
        source: art.source
        sourceSize: Qt.size(art.width * 2, art.height * 2)
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        clip: true
    }
}
