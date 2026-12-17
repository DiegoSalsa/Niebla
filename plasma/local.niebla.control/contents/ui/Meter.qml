import QtQuick
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami

Controls.Slider {
    id: meter
    property string symbol
    property string description
    property bool softMuted
    property color tint: "#bb97ec"
    implicitHeight: 38
    from: 0; to: 100; stepSize: 1
    leftPadding: 8; rightPadding: 8; topPadding: 0; bottomPadding: 0
    Accessible.name: description
    Accessible.description: Math.round(value) + " %"
    background: Rectangle {
        radius: 13
        color: "#7f4d3d66"
        border.color: meter.activeFocus ? "#e2c6f7" : "#405d4d73"
        Rectangle {
            width: Math.max(height, meter.visualPosition * parent.width)
            height: parent.height
            radius: parent.radius
            color: meter.softMuted ? "#715b84" : meter.tint
        }
        Kirigami.Icon {
            x: 11; anchors.verticalCenter: parent.verticalCenter
            width: 17; height: 17; source: meter.symbol
            isMask: true; color: meter.softMuted ? "#f2e3fb" : "#291d42"
        }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 13
            anchors.verticalCenter: parent.verticalCenter
            text: Math.round(meter.value) + " %"
            color: meter.value >= 92 && !meter.softMuted ? "#261a38" : "#f5e9fc"
            font.pixelSize: 12; font.weight: Font.DemiBold
        }
    }
    handle: Item { width: 0; height: 0 }
}
