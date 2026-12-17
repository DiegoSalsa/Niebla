import QtQuick
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami

Controls.AbstractButton {
    id: control
    required property string symbol
    property color accent: "#e5c3ff"
    property string detail: ""
    checkable: true
    implicitHeight: 57
    hoverEnabled: true
    activeFocusOnTab: true
    opacity: enabled ? 1 : 0.5
    background: Rectangle {
        radius: 14
        color: control.checked ? "#604676" : control.hovered ? "#352a44" : "#292133"
        border.width: control.activeFocus ? 1 : 0
        border.color: control.accent
        Behavior on color { ColorAnimation { duration: 130 } }
    }
    contentItem: Row {
        anchors.verticalCenter: parent.verticalCenter
        leftPadding: 11
        spacing: 9
        Kirigami.Icon {
            anchors.verticalCenter: parent.verticalCenter
            width: 19; height: 19
            source: control.symbol
            isMask: true
            color: "#f1e7f9"
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                text: control.text
                color: "#f6ecff"; font.pixelSize: 13; font.weight: Font.DemiBold
            }
            Text { text: control.detail; color: "#d4c4e2"; font.pixelSize: 10 }
        }
    }
}
