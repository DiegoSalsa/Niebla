import QtQuick
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami

Controls.AbstractButton {
    id: button
    required property string symbol
    property color ink: "#eaf3f2"
    property bool primary: false
    property color accent: "#a1dfcc"
    implicitWidth: primary ? 42 : 34
    implicitHeight: 36
    hoverEnabled: true
    opacity: enabled ? 1 : 0.34
    activeFocusOnTab: true
    Controls.ToolTip.text: text
    Controls.ToolTip.visible: hovered || activeFocus
    Controls.ToolTip.delay: 500

    background: Rectangle {
        anchors.fill: parent
        anchors.margins: 2
        radius: height / 2
        color: button.primary ? button.accent
            : (button.hovered || button.activeFocus ? "#30ffffff" : "transparent")
        scale: button.down ? 0.9 : 1
        border.width: button.activeFocus ? 1 : 0
        border.color: button.ink
        Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
        Behavior on scale {
            NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic }
        }
    }
    contentItem: Item {
        Kirigami.Icon {
            anchors.centerIn: parent
            width: 17
            height: 17
            source: button.symbol
            isMask: true
            color: button.primary ? "#172224" : button.ink
        }
    }
}
