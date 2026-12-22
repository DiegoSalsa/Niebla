// SPDX-License-Identifier: MIT
import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

Rectangle {
    id: editor
    required property var arrangement
    required property var devices
    required property string ownId
    signal placed(string peer, int x, int y)
    Layout.fillWidth: true
    implicitHeight: 240
    radius: 12
    color: "#201a2b"
    border.color: "#443655"
    clip: true

    readonly property var own: arrangement.find(item => item.id === ownId)
    readonly property real padX: (own?.width || 1920) * 0.55
    readonly property real padY: (own?.height || 1080) * 0.7
    readonly property real minX: Math.min(0, ...arrangement.map(item => item.x)) - padX
    readonly property real minY: Math.min(0, ...arrangement.map(item => item.y)) - padY
    readonly property real maxX: Math.max(1, ...arrangement.map(item => item.x + item.width)) + padX
    readonly property real maxY: Math.max(1, ...arrangement.map(item => item.y + item.height)) + padY
    readonly property real factor: Math.min((width - 10) / (maxX - minX), (height - 10) / (maxY - minY))
    readonly property real offsetX: (width - (maxX - minX) * factor) / 2
    readonly property real offsetY: (height - (maxY - minY) * factor) / 2

    function nameFor(id) {
        return id === ownId ? qsTr("Este equipo") : devices.find(device => device.id === id)?.name || qsTr("Equipo Niebla");
    }

    Repeater {
        model: editor.arrangement
        Rectangle {
            id: tile
            required property var modelData
            readonly property bool local: modelData.id === editor.ownId
            x: editor.offsetX + (modelData.x - editor.minX) * editor.factor
            y: editor.offsetY + (modelData.y - editor.minY) * editor.factor
            width: Math.max(12, modelData.width * editor.factor)
            height: Math.max(12, modelData.height * editor.factor)
            color: local ? "#403459" : "#302740"
            radius: 4
            border.color: local ? "#c3a0f3" : "#8065a8"
            border.width: local ? 2 : 1
            Repeater {
                model: tile.modelData.screens || []
                Rectangle {
                    required property var modelData
                    x: (modelData.x - tile.modelData.x) * editor.factor
                    y: (modelData.y - tile.modelData.y) * editor.factor
                    width: modelData.width * editor.factor
                    height: modelData.height * editor.factor
                    color: "transparent"
                    border.color: "#886ca4"
                    radius: 2
                }
            }
            Column {
                anchors.centerIn: parent
                width: Math.max(10, parent.width - 6)
                spacing: 2
                C.Label {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight; textFormat: Text.PlainText
                    font.pixelSize: 11; text: editor.nameFor(tile.modelData.id)
                }
                C.Label {
                    width: parent.width; horizontalAlignment: Text.AlignHCenter
                    visible: tile.height >= 32; font.pixelSize: 9; color: "#d1bfe8"
                    text: tile.modelData.width + " × " + tile.modelData.height
                }
            }
            MouseArea {
                anchors.fill: parent
                enabled: !tile.local
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                drag.target: tile
                drag.minimumX: -tile.width / 3
                drag.maximumX: editor.width - tile.width * 2 / 3
                drag.minimumY: -tile.height / 3
                drag.maximumY: editor.height - tile.height * 2 / 3
                onReleased: {
                    editor.placed(tile.modelData.id, Math.round((tile.x - editor.offsetX) / editor.factor + editor.minX),
                                  Math.round((tile.y - editor.offsetY) / editor.factor + editor.minY));
                    tile.x = Qt.binding(function() { return editor.offsetX + (tile.modelData.x - editor.minX) * editor.factor; });
                    tile.y = Qt.binding(function() { return editor.offsetY + (tile.modelData.y - editor.minY) * editor.factor; });
                }
            }
        }
    }
    C.Label {
        anchors.centerIn: parent
        visible: editor.arrangement.length === 0
        text: qsTr("Esperando la geometría de pantallas…")
    }
}
