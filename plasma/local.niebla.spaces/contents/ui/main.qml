import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.taskmanager as TaskManager
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: applet
    preferredRepresentation: fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    Layout.minimumWidth: deskInfo.numberOfDesktops * 23 + 18
    Layout.preferredWidth: Layout.minimumWidth
    Layout.minimumHeight: 22

    TaskManager.VirtualDesktopInfo { id: deskInfo }
    DBus.Properties {
        id: kwin
        service: "org.kde.KWin"
        path: "/VirtualDesktopManager"
        iface: "org.kde.KWin.VirtualDesktopManager"
    }

    fullRepresentation: Item {
        Rectangle {
            height: 14
            width: 1
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            color: "#485963"
        }
        Row {
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: 3
            Repeater {
                model: deskInfo.desktopIds
                Controls.AbstractButton {
                    id: selector
                    required property var modelData
                    required property int index
                    width: 23
                    height: 28
                    hoverEnabled: true
                    text: deskInfo.desktopNames[index] || qsTr("Escritorio %1").arg(index + 1)
                    Accessible.description: activeDesktop ? qsTr("Escritorio activo") : ""
                    activeFocusOnTab: true
                    readonly property bool activeDesktop: String(modelData) === String(deskInfo.currentDesktop)
                    Controls.ToolTip.visible: hovered || activeFocus
                    Controls.ToolTip.delay: 460
                    Controls.ToolTip.text: text
                    onClicked: kwin.properties.current = String(modelData)
                    contentItem: Item {}
                    background: Rectangle {
                        anchors.centerIn: parent
                        width: selector.activeDesktop ? 17 : 5
                        height: 5
                        radius: 2.5
                        color: selector.activeDesktop ? "#a3e8d5"
                            : (selector.hovered || selector.activeFocus ? "#dae5e9" : "#80929e")
                        Behavior on width {
                            NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic }
                        }
                        Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
                    }
                }
            }
        }
    }
}
