import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts

C.ApplicationWindow {
    id: view
    width: 680; height: 560; minimumWidth: 495; minimumHeight: 410; visible: true
    title: qsTr("Portapapeles · Niebla"); color: "#181322"
    palette.window: "#181322"; palette.base: "#2a223a"; palette.button: "#3c2e51"
    palette.buttonText: "#faefff"; palette.highlight: "#7956a2"; palette.highlightedText: "#fff4ff"
    palette.text: "#f2e7fc"; palette.windowText: "#f2e7fc"
    property var settings: backend.config()
    property var entries: []
    property string notice: ""
    function refresh() {
        settings = backend.config();
        entries = backend.search(search.text, starred.checked);
    }
    Component.onCompleted: { refresh(); search.forceActiveFocus(); }
    Connections {
        target: backend
        function onChanged() { view.refresh(); }
        function onNotice(text) { view.notice = text; dismiss.restart(); }
    }
    Timer { id: dismiss; interval: 4800; onTriggered: view.notice = "" }
    Shortcut { sequence: "Ctrl+F"; onActivated: search.forceActiveFocus() }
    Shortcut { sequence: "Ctrl+Shift+V"; enabled: view.settings.enabled; onActivated: backend.capture() }
    Shortcut { sequence: "Escape"; onActivated: view.close() }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18; spacing: 10
        RowLayout {
            C.Label { Layout.fillWidth: true; text: qsTr("Portapapeles"); font.pixelSize: 27; font.weight: Font.DemiBold }
            C.Button { text: qsTr("Guardar selección"); enabled: view.settings.enabled; onClicked: backend.capture() }
            C.ToolButton { text: "⚙"; Accessible.name: qsTr("Privacidad y persistencia"); onClicked: preferences.open() }
        }
        RowLayout {
            Layout.fillWidth: true
            C.TextField {
                id: search
                Layout.fillWidth: true; placeholderText: qsTr("Buscar texto, código o imágenes")
                enabled: view.settings.enabled
                onTextEdited: view.refresh()
                Keys.onDownPressed: { list.currentIndex = 0; list.forceActiveFocus(); }
                onAccepted: { if (view.entries.length > 0) backend.copy(view.entries[Math.max(0, list.currentIndex)].id); }
            }
            C.ToolButton { id: starred; text: qsTr("Favoritos"); checkable: true; onToggled: view.refresh() }
        }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            model: view.entries; spacing: 7
            keyNavigationEnabled: true
            C.ScrollBar.vertical: C.ScrollBar { }
            Keys.onReturnPressed: { if (currentIndex >= 0 && view.entries[currentIndex]) backend.copy(view.entries[currentIndex].id); }
            Keys.onDeletePressed: { if (currentIndex >= 0 && view.entries[currentIndex]) backend.remove(view.entries[currentIndex].id); }
            delegate: Rectangle {
                id: item
                required property var modelData
                required property int index
                width: list.width - 9
                height: modelData.kind === "image" ? 126 : modelData.kind === "code" ? 99 : 70
                radius: 13
                color: index === list.currentIndex && list.activeFocus ? "#47355f" : "#282137"
                border.color: "#453653"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 9; spacing: 9
                    Image {
                        visible: item.modelData.kind === "image"; Layout.preferredWidth: 160; Layout.fillHeight: true
                        source: item.modelData.image; fillMode: Image.PreserveAspectFit
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        C.Label { text: item.modelData.label; color: "#cdb0eb"; font.pixelSize: 11; font.weight: Font.DemiBold }
                        C.Label {
                            Layout.fillHeight: true; Layout.fillWidth: true; visible: item.modelData.kind !== "image"
                            text: item.modelData.snippet; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                            elide: Text.ElideRight; maximumLineCount: item.modelData.kind === "code" ? 4 : 2
                            font.family: item.modelData.kind === "code" ? "monospace" : "sans-serif"
                        }
                    }
                    C.ToolButton {
                        Accessible.name: qsTr("Favorito"); text: item.modelData.star ? "★" : "☆"
                        onClicked: backend.star(item.modelData.id)
                    }
                    C.Button { text: qsTr("Copiar"); onClicked: backend.copy(item.modelData.id) }
                    C.ToolButton { text: "×"; Accessible.name: qsTr("Eliminar"); onClicked: backend.remove(item.modelData.id) }
                }
            }
            C.Label {
                anchors.centerIn: parent; visible: list.count === 0
                color: "#bcaacb"; text: !view.settings.enabled ? qsTr("Historial desactivado")
                      : search.text ? qsTr("Sin coincidencias") : qsTr("Guarda una selección para iniciar el historial.")
            }
        }
        RowLayout {
            C.Label { Layout.fillWidth: true; text: view.notice; color: "#ddbef8"; font.pixelSize: 12; elide: Text.ElideRight }
            C.Button { text: qsTr("Vaciar historial"); enabled: view.entries.length > 0 || !!search.text || starred.checked; onClicked: erase.open() }
        }
    }
    C.Dialog {
        id: preferences
        anchors.centerIn: parent; modal: true; title: qsTr("Privacidad y persistencia")
        standardButtons: C.Dialog.Close
        width: Math.min(view.width - 28, 420)
        ColumnLayout {
            width: preferences.availableWidth; spacing: 9
            C.Switch { text: qsTr("Historial habilitado"); checked: view.settings.enabled; onToggled: if (checked) backend.option("enabled", true); else disable.open(); }
            C.Switch { text: qsTr("Conservar al cerrar sesión"); checked: view.settings.persist; enabled: view.settings.enabled; onToggled: backend.option("persist", checked); }
            C.Label { Layout.fillWidth: true; text: qsTr("Solo se guarda el contenido que añades aquí. Se rechazan las selecciones que su origen marque como sensibles y los formatos habituales de credenciales."); wrapMode: Text.Wrap }
        }
    }
    C.Dialog {
        id: erase
        anchors.centerIn: parent; modal: true; title: qsTr("¿Vaciar todo el historial?")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: backend.clear()
    }
    C.Dialog {
        id: disable
        anchors.centerIn: parent; modal: true; title: qsTr("¿Desactivar y vaciar el historial?")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: backend.option("enabled", false)
        onRejected: view.refresh()
    }
}
