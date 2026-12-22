import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

Rectangle {
    id: root
    property string title
    property string detail
    property bool toggle: false
    property bool value: false
    property string action: "Abrir"
    signal activated
    signal switched(bool value)
    Layout.fillWidth: true
    implicitHeight: 58
    radius: 11; color: "#252035"; border.color: "#413452"
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 13; anchors.rightMargin: 13
        ColumnLayout {
            Layout.fillWidth: true; spacing: 3
            Label { Layout.fillWidth: true; text: root.title; textFormat: Text.PlainText; font.weight: Font.DemiBold; elide: Text.ElideRight }
            Label { Layout.fillWidth: true; text: root.detail; textFormat: Text.PlainText; color: "#c7b7d5"; font.pixelSize: 11; elide: Text.ElideRight; visible: text.length > 0 }
        }
        Switch { visible: root.toggle; checked: root.value; Accessible.name: root.title; onToggled: root.switched(checked) }
        Button { visible: !root.toggle; text: root.action; onClicked: root.activated() }
    }
    component Label: C.Label {}
    component Switch: C.Switch {}
    component Button: C.Button {}
}
