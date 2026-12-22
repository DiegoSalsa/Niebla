import QtQuick
import QtQuick.Controls as C
import QtQuick.Layouts
import org.kde.plasma.workspace.dbus as DBus

C.ApplicationWindow {
    id: window
    visible: true; width: 866; height: 689; minimumWidth: 660; minimumHeight: 490
    title: qsTr("Niebla Settings"); color: "#181322"
    palette.window: "#181322"; palette.base: "#252035"; palette.alternateBase: "#2d243c"
    palette.button: "#3c2e51"; palette.buttonText: "#faefff"; palette.highlight: "#7956a2"
    palette.highlightedText: "#fff4ff"; palette.text: "#f2e7fc"; palette.windowText: "#f2e7fc"
    property var status: backend.snapshot()
    property string settingsRevision: backend.settingsRevision()
    property int section: 0
    property string editing: status.profile || "cotidiano"
    property string note: ""
    property string diagnostic: ""
    property var saved: []
    readonly property var pages: [qsTr("Apariencia"), qsTr("Escritorio"), qsTr("Comportamiento"), qsTr("Rendimiento"), qsTr("Sistema"), qsTr("Perfiles"), qsTr("Niebla Link")]
    readonly property var profileKeys: ["desarrollo", "cotidiano", "concentracion", "ahorro"]
    readonly property var modeKeys: ["solar", "clock", "dawn", "day", "dusk", "night"]
    readonly property bool hasBattery: batteryDevice.properties.IsPresent === true && batteryDevice.properties.Type === 2
    DBus.Properties {
        id: batteryDevice
        busType: DBus.BusType.System
        service: "org.freedesktop.UPower"
        path: "/org/freedesktop/UPower/devices/DisplayDevice"
        iface: "org.freedesktop.UPower.Device"
    }
    Connections {
        target: backend
        function onMade() { window.status = backend.snapshot(); window.settingsRevision = backend.settingsRevision(); }
        function onNotice(message) { window.note = message; hideToast.restart(); }
        function onDiagnosis(result) { window.diagnostic = result; }
    }
    Timer {
        interval: 1800; repeat: true; running: window.active
        onTriggered: {
            const revision = backend.settingsRevision();
            if (window.settingsRevision !== revision) {
                window.settingsRevision = revision;
                window.status = backend.snapshot();
            }
        }
    }
    Timer { id: hideToast; interval: 6500; onTriggered: window.note = "" }
    RowLayout {
        anchors.fill: parent; anchors.margins: 22; spacing: 19
        Rectangle {
            Layout.preferredWidth: 171; Layout.fillHeight: true; radius: 17; color: "#231b31"; border.color: "#39304b"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 11; spacing: 6
                C.Label { Layout.leftMargin: 11; Layout.topMargin: 7; text: qsTr("Niebla Settings"); font.pixelSize: 19; font.weight: Font.DemiBold }
                C.Label {
                    Layout.leftMargin: 11; Layout.topMargin: 1; Layout.bottomMargin: 13
                    text: window.status.profiles[window.status.profile]?.name || qsTr("Cotidiano")
                    color: "#c9adeb"; font.pixelSize: 12
                }
                Repeater {
                    model: window.pages
                    C.ItemDelegate {
                        id: nav
                        required property int index; required property string modelData
                        Layout.fillWidth: true; implicitHeight: 34; text: modelData; highlighted: window.section === index
                        background: Rectangle { radius: 8; color: nav.highlighted ? "#594073" : nav.hovered ? "#3b2a50" : "transparent" }
                        onClicked: window.section = index
                    }
                }
                Item { Layout.fillHeight: true }
                C.Label { Layout.leftMargin: 10; text: "Niebla " + window.status.version; color: "#a993bb"; font.pixelSize: 11 }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 12
            C.Label { text: window.pages[window.section]; font.pixelSize: 30; font.weight: Font.DemiBold }
            C.ScrollView {
                id: scroller
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                contentWidth: availableWidth
                Loader {
                    width: scroller.availableWidth - 3
                    sourceComponent: [
                        appearance, desktop, behavior, performance, system, profiles, link
                    ][window.section]
                }
            }
            C.Label {
                Layout.fillWidth: true; visible: window.note.length > 0; text: window.note
                color: "#e5c9ff"; wrapMode: Text.Wrap; font.pixelSize: 12
            }
        }
    }
    Component {
        id: link
        LinkSettings { settings: backend }
    }
    Component {
        id: appearance
        ColumnLayout {
            spacing: 8
            SettingRow { title: qsTr("Fondos dinámicos"); detail: qsTr("Paisaje, horario y monitor"); onActivated: backend.open("fondo") }
            RowLayout {
                Layout.fillWidth: true
                C.Label { Layout.fillWidth: true; text: qsTr("Iluminación del paisaje") }
                C.ComboBox {
                    model: [qsTr("Horario solar"), qsTr("Horario fijo"), qsTr("Amanecer"), qsTr("Día"), qsTr("Atardecer"), qsTr("Noche")]
                    onActivated: backend.wallpaper("schedule", window.modeKeys[currentIndex])
                }
            }
            SettingRow { title: qsTr("Paleta cromática"); detail: qsTr("Colores de aplicaciones y contraste"); onActivated: backend.open("colores") }
            SettingRow { title: qsTr("Transparencias"); detail: qsTr("Estilo de Plasma y superficies de panel"); onActivated: backend.open("transparencias") }
            SettingRow { title: qsTr("Desenfoque"); detail: qsTr("Efecto de KWin"); toggle: true; value: window.status.blur; onSwitched: value => backend.module("blur", value) }
            SettingRow { title: qsTr("Iconos"); detail: qsTr("Temas y vista previa"); onActivated: backend.open("iconos") }
            SettingRow { title: qsTr("Tipografía"); detail: qsTr("Fuentes, tamaño y renderizado"); onActivated: backend.open("tipografia") }
        }
    }
    Component {
        id: desktop
        ColumnLayout {
            spacing: 8
            SettingRow { title: qsTr("Dock y cápsulas superiores"); detail: qsTr("Entra al modo de edición de Plasma"); action: qsTr("Editar"); onActivated: backend.open("panel") }
            SettingRow {
                title: qsTr("Isla de actividad"); detail: qsTr("Expande la cápsula del reloj cuando hay eventos")
                toggle: true; value: !!window.status.modules.island; onSwitched: value => backend.module("island", value)
            }
            SettingRow {
                title: qsTr("Centro de control"); detail: qsTr("Acceso en la cápsula derecha")
                toggle: true; value: !!window.status.modules.control; onSwitched: value => backend.module("control", value)
            }
            SettingRow {
                title: qsTr("Widget musical"); detail: qsTr("Representación de Swiftify en el escritorio")
                toggle: true; value: !!window.status.modules.media; onSwitched: value => backend.module("media", value)
            }
            SettingRow { title: qsTr("Spotlight"); detail: qsTr("KRunner · Meta + Espacio"); onActivated: backend.open("spotlight") }
            SettingRow { title: qsTr("Portapapeles visual"); detail: qsTr("Historial, favoritos y persistencia"); onActivated: backend.open("clipboard") }
        }
    }
    Component {
        id: behavior
        ColumnLayout {
            spacing: 8
            SettingRow { title: qsTr("Animaciones"); detail: qsTr("Efectos nativos de KWin"); onActivated: backend.open("animaciones") }
            SettingRow { title: qsTr("Gesto para mostrar el escritorio"); detail: qsTr("Pellizco de tres dedos"); toggle: true; value: window.status.gesture; onSwitched: value => backend.module("gesture", value) }
            SettingRow { title: qsTr("Mosaico automático"); detail: qsTr("Meta + Alt + T alterna durante la sesión"); toggle: true; value: window.status.tiling; onSwitched: value => backend.module("tiling", value) }
            SettingRow { title: qsTr("Atajos de teclado"); detail: qsTr("Acciones globales de Plasma"); onActivated: backend.open("atajos") }
        }
    }
    Component {
        id: performance
        ColumnLayout {
            spacing: 8
            SettingRow {
                visible: window.hasBattery
                title: qsTr("Pausa con batería"); detail: qsTr("Detiene el movimiento del paisaje")
                action: qsTr("Activar"); onActivated: backend.wallpaper("battery", "true")
            }
            SettingRow { title: qsTr("Pausa con ventana maximizada"); action: qsTr("Activar"); onActivated: backend.wallpaper("cover", "true") }
            SettingRow {
                title: window.hasBattery ? qsTr("Energía y comportamiento con batería") : qsTr("Energía")
                detail: window.hasBattery ? qsTr("Suspensión, carga y ahorro en KDE") : qsTr("Suspensión y ahorro en KDE")
                onActivated: backend.open("energia")
            }
            RowLayout {
                C.Label { Layout.fillWidth: true; text: qsTr("Perfil energético") }
                C.Button { text: qsTr("Ahorro"); onClicked: backend.power("power-saver") }
                C.Button { text: qsTr("Equilibrado"); onClicked: backend.power("balanced") }
                C.Button { text: qsTr("Rendimiento"); onClicked: backend.power("performance") }
            }
            SettingRow { title: qsTr("Consumo de módulos"); detail: qsTr("Memoria proporcional de los servicios activos"); action: qsTr("Medir"); onActivated: backend.diagnostics() }
            C.Label { Layout.fillWidth: true; text: window.diagnostic; visible: text.length > 0; wrapMode: Text.Wrap; font.family: "monospace" }
        }
    }
    Component {
        id: system
        ColumnLayout {
            spacing: 8
            SettingRow { title: qsTr("Respaldo"); detail: qsTr("Guarda los ajustes de Niebla y Plasma en una carpeta privada"); action: qsTr("Crear copia"); onActivated: backend.backup() }
            SettingRow { title: qsTr("Restauración"); detail: qsTr("Selecciona una copia y reemplaza sus ajustes gestionados"); onActivated: { window.saved = backend.backups(); restoreDialog.open(); } }
            SettingRow { title: qsTr("Versiones y diagnóstico"); detail: qsTr("Niebla, Plasma y servicios activos"); action: qsTr("Consultar"); onActivated: backend.diagnostics() }
            C.Label { Layout.fillWidth: true; text: window.diagnostic; visible: text.length > 0; wrapMode: Text.Wrap; font.family: "monospace" }
            SettingRow { title: qsTr("Actualizaciones"); detail: qsTr("Abre la vista de actualizaciones de Discover"); onActivated: backend.open("updates") }
        }
    }
    Component {
        id: profiles
        ColumnLayout {
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                C.ComboBox {
                    Layout.fillWidth: true
                    model: window.profileKeys.map(key => window.status.profiles[key].name)
                    currentIndex: Math.max(0, window.profileKeys.indexOf(window.editing))
                    onActivated: window.editing = window.profileKeys[currentIndex]
                }
                C.Button { text: qsTr("Aplicar perfil"); onClicked: backend.profile(window.editing) }
            }
            Repeater {
                model: [
                    {id: "silence", label: qsTr("No molestar"), detail: qsTr("Silencia temporalmente avisos normales")},
                    {id: "battery", label: qsTr("Pausa del fondo con batería")},
                    {id: "cover", label: qsTr("Pausa al maximizar")},
                    {id: "island", label: qsTr("Isla de actividad")},
                    {id: "control", label: qsTr("Centro de control")},
                    {id: "tiling", label: qsTr("Mosaico automático")}
                ]
                SettingRow {
                    required property var modelData
                    visible: modelData.id !== "battery" || window.hasBattery
                    title: modelData.label; detail: modelData.detail || ""; toggle: true
                    value: !!window.status.profiles[window.editing][modelData.id]
                    onSwitched: value => backend.save(window.editing, modelData.id, value)
                }
            }
            RowLayout {
                C.Label { Layout.fillWidth: true; text: qsTr("Iluminación del paisaje") }
                C.ComboBox {
                    model: [qsTr("Horario solar"), qsTr("Horario fijo"), qsTr("Amanecer"), qsTr("Día"), qsTr("Atardecer"), qsTr("Noche")]
                    currentIndex: Math.max(0, window.modeKeys.indexOf(window.status.profiles[window.editing].schedule))
                    onActivated: backend.save(window.editing, "schedule", window.modeKeys[currentIndex])
                }
            }
            RowLayout {
                C.Label { Layout.fillWidth: true; text: qsTr("Duración de animaciones") }
                C.ComboBox {
                    model: ["0.5", "0.85", "0.9", "1.0", "1.05", "1.25"]
                    currentIndex: model.indexOf(window.status.profiles[window.editing].speed)
                    onActivated: backend.save(window.editing, "speed", currentText)
                }
            }
            RowLayout {
                C.Label { Layout.fillWidth: true; text: qsTr("Perfil energético") }
                C.ComboBox {
                    property var ids: ["power-saver", "balanced", "performance"]
                    model: [qsTr("Ahorro"), qsTr("Equilibrado"), qsTr("Rendimiento")]
                    currentIndex: ids.indexOf(window.status.profiles[window.editing].energy)
                    onActivated: backend.save(window.editing, "energy", ids[currentIndex])
                }
            }
        }
    }
    C.Dialog {
        id: restoreDialog
        anchors.centerIn: parent
        modal: true; title: qsTr("Restaurar ajustes de Niebla")
        standardButtons: C.Dialog.Cancel
        ColumnLayout {
            width: 340
            C.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: qsTr("Se guardará una copia nueva antes de restaurar la seleccionada.") }
            C.ComboBox { id: chosen; Layout.fillWidth: true; model: window.saved }
            C.Button {
                enabled: !!chosen.currentText; text: qsTr("Restaurar copia")
                onClicked: { backend.restore(chosen.currentText); restoreDialog.close(); }
            }
        }
    }
}
