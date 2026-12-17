import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

Rectangle {
    id: segments
    property var model: []
    property string current
    signal selected(string id)
    implicitHeight: 34; radius: 11
    color: "#713d3154"; border.color: "#405d4d73"
    RowLayout {
        anchors.fill: parent; anchors.margins: 3; spacing: 3
        Repeater {
            model: segments.model
            Controls.AbstractButton {
                id: segment
                required property var modelData
                Layout.fillWidth: true; Layout.fillHeight: true
                text: modelData.label; checkable: true; checked: segments.current === modelData.id
                hoverEnabled: true
                background: Rectangle {
                    radius: 8
                    color: segment.checked ? "#745391" : segment.hovered ? "#625172" : "transparent"
                    border.color: segment.activeFocus ? "#ddc2fb" : "transparent"
                    Behavior on color { ColorAnimation { duration: 145 } }
                }
                contentItem: Text {
                    text: segment.text; color: segment.checked ? "#fff2ff" : "#dfcfee"
                    font.pixelSize: 11; font.weight: segment.checked ? Font.DemiBold : Font.Normal
                    elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                }
                onClicked: segments.selected(modelData.id)
            }
        }
    }
}
