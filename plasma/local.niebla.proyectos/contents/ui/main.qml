// SPDX-License-Identifier: MIT
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: projects
    switchWidth: 390
    switchHeight: 365
    readonly property var snapshot: parse(data.properties.ProjectsState)
    readonly property var build: parse(data.properties.Build)
    function parse(value) {
        try { return JSON.parse(value || "{}"); }
        catch (error) { return {}; }
    }
    function call(service, path, iface, method, args) {
        DBus.SessionBus.asyncCall({service: service, path: path, iface: iface, member: method,
            arguments: args}, function() {}, function() {});
    }
    function refresh() { call("org.niebla.Sistema", "/org/niebla/Sistema", "org.niebla.Sistema", "Projects", []); }
    function open(path) { call("org.niebla.Spotlight", "/org/niebla/Spotlight", "org.niebla.Spotlight", "OpenProject", [path]); }
    DBus.Properties { id: data; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
    Timer { running: projects.expanded; interval: 5500; repeat: true; triggeredOnStart: true; onTriggered: projects.refresh() }

    compactRepresentation: Controls.AbstractButton {
        implicitWidth: 28
        implicitHeight: 30
        text: qsTr("Proyectos")
        background: Item {}
        contentItem: Item {
            Kirigami.Icon { anchors.centerIn: parent; width: 17; height: 17; source: "folder-development-symbolic"; isMask: true; color: "#e0caf8" }
            Rectangle { anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 4; width: 5; height: 5; radius: 3; color: "#a3e4c7"; visible: (projects.build.count ?? 0) > 0 }
        }
        onClicked: projects.expanded = !projects.expanded
    }
    fullRepresentation: ColumnLayout {
        Layout.minimumWidth: 322; Layout.preferredWidth: 360
        Layout.minimumHeight: 208; Layout.preferredHeight: 292; Layout.maximumHeight: 316
        spacing: 5
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 10
            Text { Layout.fillWidth: true; text: qsTr("Proyectos"); color: "#f8edff"; font.pixelSize: 21; font.weight: Font.DemiBold }
            Controls.ToolButton { text: qsTr("Abrir lanzador"); onClicked: projects.open("") }
        }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8
            model: projects.snapshot.entries ?? []
            spacing: 6; clip: true
            Controls.ScrollBar.vertical: Controls.ScrollBar { policy: Controls.ScrollBar.AsNeeded }
            delegate: Controls.AbstractButton {
                id: row
                required property var modelData
                width: list.width - 7; height: 56
                text: modelData.name
                background: Rectangle { radius: 9; color: row.hovered ? "#52416d" : "#312744" }
                contentItem: RowLayout {
                    spacing: 8
                    Item { Layout.preferredWidth: 6 }
                    Kirigami.Icon { Layout.preferredWidth: 20; Layout.preferredHeight: 20; source: "folder-code-symbolic"; isMask: true; color: "#d6b8fa" }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        Text { Layout.fillWidth: true; text: row.modelData.name; elide: Text.ElideRight; textFormat: Text.PlainText; color: "#f6edfd"; font.weight: Font.DemiBold }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; color: "#d5c2e5"; font.pixelSize: 11
                            text: [row.modelData.branch, row.modelData.ports.length ? qsTr("Puertos %1").arg(row.modelData.ports.join(", "))
                                : row.modelData.running ? qsTr("Tarea en curso") : qsTr("Sin servicios de Niebla")].filter(Boolean).join(" · ")
                        }
                    }
                    Item { Layout.preferredWidth: 7 }
                }
                onClicked: projects.open(modelData.path)
            }
            Text { anchors.centerIn: parent; visible: list.count === 0; text: qsTr("Abre el lanzador para registrar un proyecto."); color: "#c5b5d9" }
        }
    }
}
