import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Controls.AbstractButton {
    id: tile
    property string symbol
    property string caption
    checkable: true
    implicitHeight: 58
    hoverEnabled: true
    background: Rectangle {
        radius: 15
        color: tile.checked ? "#8b6558a4" : tile.hovered ? "#76534770" : "#6c32284a"
        border.color: tile.activeFocus ? "#d5b1f4" : "#365d4d73"
        Behavior on color { ColorAnimation { duration: 145 } }
    }
    contentItem: RowLayout {
        spacing: 9
        Item { Layout.preferredWidth: 4 }
        Rectangle {
            Layout.preferredWidth: 31; Layout.preferredHeight: 31
            radius: 16
            color: tile.checked ? "#c49cee" : "#684f79"
            Kirigami.Icon {
                anchors.centerIn: parent; width: 16; height: 16
                source: tile.symbol; isMask: true
                color: tile.checked ? "#291d3d" : "#f5e8fc"
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Text {
                Layout.fillWidth: true; elide: Text.ElideRight
                text: tile.text; color: "#f2eaf9"; font.weight: Font.DemiBold; font.pixelSize: 13
            }
            Text {
                Layout.fillWidth: true; elide: Text.ElideRight
                text: tile.caption; color: "#d1c1e0"; font.pixelSize: 10
            }
        }
        Item { Layout.preferredWidth: 4 }
    }
}
