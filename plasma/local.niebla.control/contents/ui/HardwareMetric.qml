// SPDX-License-Identifier: MIT
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Rectangle {
    id: metric
    required property string name
    required property string symbol
    required property real value
    required property color tint
    property string unit: "%"
    property string detail
    readonly property bool available: Number.isFinite(value)
    readonly property bool percentage: unit === "%"
    readonly property string reading: available ? qsTr("%1 %2").arg(Math.round(value)).arg(unit) : qsTr("—")

    implicitWidth: 78
    implicitHeight: 74
    radius: 13
    color: "#6d2d2444"
    border.color: "#505b4970"
    Accessible.role: Accessible.StaticText
    Accessible.name: name + " " + (available ? reading : qsTr("Sin lectura"))
    Accessible.description: detail

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 9
        anchors.rightMargin: 9
        anchors.topMargin: 6
        anchors.bottomMargin: 6
        spacing: 2

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            Kirigami.Icon {
                Layout.preferredWidth: 13
                Layout.preferredHeight: 13
                source: metric.symbol
                isMask: true
                color: metric.tint
            }
            Text {
                Layout.fillWidth: true
                text: metric.name
                elide: Text.ElideRight
                color: "#d6c9e5"
                font.pixelSize: 11
                font.weight: Font.DemiBold
            }
        }
        Text {
            Layout.fillWidth: true
            text: metric.reading
            elide: Text.ElideRight
            color: metric.available ? "#f6edfd" : "#b8a6c9"
            font.pixelSize: 18
            font.weight: Font.DemiBold
        }
        Text {
            Layout.fillWidth: true
            visible: !!text
            text: metric.available ? metric.detail : qsTr("Sin lectura")
            elide: Text.ElideRight
            color: "#c3afd5"
            font.pixelSize: 9
        }
        Item { Layout.fillHeight: true }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 3
            visible: metric.available && metric.percentage
            radius: 2
            color: "#544362"
            Rectangle {
                width: parent.width * Math.max(0, Math.min(100, metric.value)) / 100
                height: parent.height
                radius: 2
                color: metric.tint
                Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            }
        }
    }
}
