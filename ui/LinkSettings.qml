// SPDX-License-Identifier: MIT
import QtQuick
import QtQuick.Controls as C
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.plasma.workspace.dbus as DBus
import "../plasma/local.niebla.control/contents/ui" as Control

ColumnLayout {
    id: link
    required property var settings
    spacing: 9

    readonly property string service: "org.niebla.Link"
    readonly property string path: "/org/niebla/Link"
    readonly property var state: decode(status.properties.State)
    readonly property var devices: state.devices || []
    readonly property var desktop: state.desktop || ({})
    readonly property var selected: devices.find(device => device.id === selectedId)
    property string selectedId
    property bool enabledByUser: settings.linkEnabled()
    property string notice
    readonly property var settingCategories: [
        {key: "profiles", name: qsTr("Perfiles de Niebla")},
        {key: "active", name: qsTr("Perfil activo")},
        {key: "wallpaper", name: qsTr("Fondo y animaciones")},
        {key: "modules", name: qsTr("Módulos del escritorio")},
        {key: "weather", name: qsTr("Ciudad y clima")}
    ]

    function decode(value) {
        try { return JSON.parse(value || "{}"); }
        catch (error) { return {}; }
    }

    function call(member, args, done) {
        DBus.SessionBus.asyncCall({service: service, path: path, iface: service, member: member,
                                   signature: member === "Act" ? "(sss)" : "(s)", arguments: args},
            function (reply) { if (done) done(reply.value); },
            function (reply) { link.notice = reply.error.message || qsTr("No se pudo contactar a Niebla Link."); });
    }

    function act(action, device, value) {
        notice = "";
        call("Act", [action, device, value ?? ""]);
    }

    function settingsOptions(categories, automatic) {
        act("settingsOptions", selectedId, JSON.stringify({categories: categories, automatic: automatic}));
    }

    function openAudio(enabled, automatic) {
        audioDialog.peer = selectedId;
        audioDialog.activate = enabled;
        audioDialog.automatic = automatic;
        audioDialog.mode = selected?.desktopOptions?.audio?.mode || "all";
        audioDialog.selectedApps = (selected?.desktopOptions?.audio?.applications || []).slice();
        audioDialog.refresh();
        audioDialog.open();
    }

    function connectionText(device) {
        if (!device.available) return qsTr("Fuera de línea");
        if (!device.paired) return qsTr("Disponible para emparejar");
        if (device.status === "online") return qsTr("Conexión verificada");
        if (device.status === "unreachable") return qsTr("Sin conexión autenticada");
        return qsTr("Visible en la red");
    }

    function reading(name) {
        const value = selected?.metrics?.[name];
        return typeof value === "number" ? value : NaN;
    }

    Connections {
        target: link.settings
        function onLinkChanged() { link.enabledByUser = link.settings.linkEnabled(); }
    }

    DBus.Properties {
        id: status
        service: link.service
        path: link.path
        iface: link.service
    }

    Timer {
        interval: 4000
        repeat: true
        triggeredOnStart: true
        running: link.enabledByUser && link.selected?.paired === true && link.selected.available
        onTriggered: link.call("Act", ["monitor", link.selectedId, ""])
    }
    onSelectedIdChanged: {
        if (selected?.paired && selected.available)
            call("Act", ["monitor", selectedId, ""]);
    }

    SettingRow {
        title: qsTr("Activar Niebla Link")
        detail: qsTr("Conectar equipos Niebla en la misma red local")
        toggle: true
        value: link.enabledByUser
        onSwitched: value => {
            link.notice = "";
            link.settings.toggleLink(value);
            link.enabledByUser = link.settings.linkEnabled();
        }
    }

    C.Label {
        Layout.fillWidth: true
        visible: link.enabledByUser && (!link.state.id || !link.state.discovery || !!link.state.error)
        text: link.state.error || (!link.state.id ? qsTr("El servicio no está disponible.")
                                                 : qsTr("Avahi no está disponible para descubrir equipos."))
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: link.enabledByUser && !!link.state.id
        spacing: 8

        C.Label {
            text: link.state.version === "1.2" ? qsTr("1.2 · Escritorio compartido") : link.state.version === "1.1" ? qsTr("1.1 · Continuidad") : ""
            visible: !!text
            color: "#c9adeb"
        }
        C.Label { text: qsTr("Código de este equipo"); font.weight: Font.DemiBold }
        C.TextField {
            Layout.fillWidth: true
            readOnly: true
            selectByMouse: true
            font.family: "monospace"
            Accessible.name: qsTr("Código de este equipo")
            text: link.state.id || ""
        }

        SettingRow {
            title: qsTr("Niebla Remote")
            detail: link.state.remote?.peer ? qsTr("Sesión remota · ") + (link.state.remote.status === "pending" ? qsTr("Esperando autorización") : qsTr("Conectada")) : qsTr("Escritorio remoto desde Android")
            action: link.state.remote?.peer ? qsTr("Desconectar") : qsTr("Añadir teléfono")
            onActivated: {
                if (link.state.remote?.peer) link.act("remoteStop", link.state.remote.peer, "");
                else mobilePair.open();
            }
        }

        SettingRow {
            visible: !!link.state.remoteCodex?.peer
            title: qsTr("Codex · Niebla Remote")
            detail: qsTr("Conexión activa")
            action: qsTr("Desconectar")
            onActivated: link.act("remoteStop", link.state.remoteCodex.peer, "")
        }

        SettingRow {
            title: qsTr("Conexiones por Internet")
            detail: link.state.remoteNetwork?.error || (link.state.remoteNetwork?.relay ? qsTr("Retransmisor disponible") : link.state.remoteNetwork?.direct ? qsTr("Escucha directa habilitada") : qsTr("Solo red local"))
            action: qsTr("Configurar")
            onActivated: remoteNetwork.open()
        }

        RowLayout {
            Layout.fillWidth: true
            C.Label {
                Layout.fillWidth: true
                text: qsTr("Equipos")
                font.weight: Font.DemiBold
            }
            C.Button {
                text: qsTr("Archivos recibidos")
                icon.name: "folder-download"
                onClicked: link.settings.openLinkInbox()
            }
        }
        C.Label {
            Layout.fillWidth: true
            visible: link.devices.length === 0
            text: qsTr("Activa Niebla Link en otro equipo conectado a la misma red.")
            wrapMode: Text.Wrap
        }
        Repeater {
            model: link.devices
            SettingRow {
                required property var modelData
                title: modelData.name || qsTr("Equipo Niebla")
                detail: link.connectionText(modelData) + " · " + modelData.id.slice(0, 8)
                action: modelData.id === link.selectedId ? qsTr("Seleccionado") : qsTr("Seleccionar")
                onActivated: link.selectedId = modelData.id
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: !!link.selected
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                C.Label {
                    Layout.fillWidth: true
                    text: link.selected?.name || ""
                    textFormat: Text.PlainText
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                C.Button {
                    visible: link.selected?.paired !== true
                    enabled: link.selected?.available === true && !link.selected.busy
                    text: qsTr("Emparejar")
                    onClicked: {
                        pairing.peer = link.selectedId;
                        peerCode.clear();
                        pairing.open();
                    }
                }
                C.Button {
                    visible: link.selected?.paired === true
                    text: qsTr("Olvidar equipo")
                    onClicked: {
                        forgetting.peer = link.selectedId;
                        forgetting.open();
                    }
                }
            }

            C.Label {
                visible: link.selected?.paired === true
                text: qsTr("Permitir a este equipo")
                font.weight: Font.DemiBold
            }
            Repeater {
                model: [
                    { key: "clipboard", name: qsTr("Enviar texto a mi portapapeles") },
                    { key: "files", name: qsTr("Enviarme archivos") },
                    { key: "metrics", name: qsTr("Consultar mi CPU, RAM y GPU") },
                    { key: "settings", name: qsTr("Sincronizar mis ajustes de Niebla") },
                    { key: "terminal", name: qsTr("Abrir una terminal de mi usuario") },
                    { key: "projects", name: qsTr("Continuar mis proyectos compartidos") },
                    { key: "wake", name: qsTr("Permitir preparar mi encendido remoto") },
                    { key: "input", name: qsTr("Controlar mi teclado y puntero") },
                    { key: "audio", name: qsTr("Compartir audio conmigo") },
                    { key: "remoteScreen", name: qsTr("Remote · Ver mis pantallas") },
                    { key: "remoteInput", name: qsTr("Remote · Controlar mi escritorio") },
                    { key: "remoteAudio", name: qsTr("Remote · Escuchar mi salida de audio") },
                    { key: "remoteUnattended", name: qsTr("Remote · Recordar la autorización de Wayland") },
                    { key: "remoteCodex", name: qsTr("Remote · Consultar mis sesiones de Codex") },
                    { key: "remoteCodexControl", name: qsTr("Remote · Continuar sesiones de Codex") },
                    { key: "remoteCodexApproval", name: qsTr("Remote · Resolver autorizaciones de Codex") }
                ]
                SettingRow {
                    required property var modelData
                    visible: link.selected?.paired === true
                    title: modelData.name
                    toggle: !["terminal", "input"].includes(modelData.key) || (link.selected?.allowed || []).includes(modelData.key)
                    action: qsTr("Autorizar")
                    value: (link.selected?.allowed || []).includes(modelData.key)
                    onActivated: {
                        if (modelData.key === "input") {
                            inputPermission.peer = link.selectedId;
                            inputPermission.open();
                        } else {
                            terminalPermission.peer = link.selectedId;
                            terminalPermission.open();
                        }
                    }
                    onSwitched: allowed => {
                        link.act(allowed ? "allow" : "revoke", link.selectedId, modelData.key);
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true
                C.Button {
                    Layout.fillWidth: true
                    enabled: link.selected?.status === "online" && !link.selected.busy
                    text: qsTr("Enviar portapapeles")
                    onClicked: {
                        clipPreview.preview = link.settings.linkClipboardText();
                        if (clipPreview.preview) {
                            clipPreview.peer = link.selectedId;
                            clipPreview.open();
                        }
                    }
                }
                C.Button {
                    Layout.fillWidth: true
                    enabled: link.selected?.status === "online" && !link.selected.busy
                    text: qsTr("Enviar archivo")
                    onClicked: {
                        files.peer = link.selectedId;
                        files.open();
                    }
                }
            }
            C.Button {
                visible: link.selected?.hasText === true
                text: qsTr("Copiar texto recibido")
                onClicked: link.call("TakeText", [link.selectedId], function(text) {
                    link.settings.linkCopyText(text);
                })
            }
            C.Button {
                visible: link.selected?.paired === true
                enabled: link.selected?.status === "online"
                text: qsTr("Abrir terminal remota")
                onClicked: link.act("openTerminal", link.selectedId, "")
            }
            SettingRow {
                visible: link.selected?.paired === true
                title: qsTr("Wake-on-LAN")
                detail: link.selected?.canWake ? qsTr("Datos de encendido guardados") : qsTr("Autoriza el encendido en el otro equipo mientras esté conectado")
                action: qsTr("Encender equipo")
                enabled: !!link.selected?.canWake && !link.selected.available
                onActivated: link.act("wake", link.selectedId, "")
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true && (link.selected?.allowed || []).includes("input")
                C.Label { text: qsTr("Mouse y teclado compartidos"); font.weight: Font.DemiBold }
                SettingRow {
                    title: qsTr("Habilitar periféricos")
                    detail: link.selected?.inputConnected ? qsTr("Conectado por TLS") : qsTr("Autoriza ambos equipos en el portal de Wayland")
                    toggle: true; value: link.selected?.inputEnabled || false
                    onSwitched: enabled => link.act("inputOptions", link.selectedId, JSON.stringify({enabled: enabled,
                        automatic: enabled && (link.selected?.desktopOptions?.input?.automatic || false)}))
                }
                SettingRow {
                    title: qsTr("Activación automática de periféricos")
                    toggle: true; value: link.selected?.desktopOptions?.input?.automatic || false
                    onSwitched: automatic => link.act("inputOptions", link.selectedId, JSON.stringify({
                        enabled: automatic || (link.selected?.inputEnabled || false), automatic: automatic}))
                }
                SettingRow {
                    title: qsTr("Portapapeles compartido al cambiar de equipo")
                    detail: link.desktop.clipboardAvailable ? qsTr("Actívalo en ambos equipos · texto de hasta 64 KiB") : qsTr("Requiere el paquete wl-clipboard")
                    toggle: true; value: (link.selected?.allowed || []).includes("clipboardSync")
                    onSwitched: allowed => link.act(allowed ? "allow" : "revoke", link.selectedId, "clipboardSync")
                }
                C.Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: qsTr("Cruza un borde compartido para cambiar de equipo. Durante la captura, Ctrl+Alt+Mayús+Espacio cambia de destino y Ctrl+Alt+Mayús+Esc devuelve el control local.")
                }
                C.Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: link.selected?.inputError || (link.desktop.inputTarget ? qsTr("Controlando otro equipo") : link.desktop.inputSource ?
                        qsTr("Este equipo recibe periféricos") : link.desktop.inputArmed ? qsTr("Barreras activas") : "")
                    visible: !!text
                }
                C.Button {
                    text: qsTr("Recuperar control local")
                    enabled: !!link.desktop.inputTarget || !!link.desktop.inputSource
                    onClicked: link.act("releaseInput", link.selectedId, "")
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true
                C.Label { text: qsTr("Distribución de pantallas"); font.weight: Font.DemiBold }
                C.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: qsTr("Arrastra los equipos para unir sus bordes en la distribución local.") }
                LinkDesktopLayout {
                    arrangement: link.desktop.layout || []
                    ownId: link.state.id || ""
                    devices: link.devices
                    onPlaced: (peer, x, y) => link.act("desktopLayout", peer, JSON.stringify({x: x, y: y}))
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true && (link.selected?.allowed || []).includes("audio")
                C.Label { text: qsTr("Audio compartido"); font.weight: Font.DemiBold }
                SettingRow {
                    title: qsTr("Audio bidireccional")
                    detail: link.desktop.audioPeer === link.selectedId ? qsTr("Audio conectado") : qsTr("Un equipo por sesión")
                    toggle: link.selected?.audioEnabled || false
                    value: link.selected?.audioEnabled || false
                    action: qsTr("Activar")
                    onActivated: link.openAudio(true, link.selected?.desktopOptions?.audio?.automatic || false)
                    onSwitched: enabled => {
                        if (!enabled) link.act("audioOptions", link.selectedId, JSON.stringify({enabled: false, automatic: false,
                            mode: link.selected?.desktopOptions?.audio?.mode || "all", applications: link.selected?.desktopOptions?.audio?.applications || []}));
                    }
                }
                SettingRow {
                    title: qsTr("Activación automática de audio")
                    detail: link.selected?.desktopOptions?.audio?.automatic ? qsTr("Activada") : qsTr("Desactivada")
                    action: qsTr("Configurar")
                    onActivated: link.openAudio(link.selected?.audioEnabled || false, link.selected?.desktopOptions?.audio?.automatic || false)
                }
                C.Button {
                    text: qsTr("Configurar fuente de audio")
                    onClicked: link.openAudio(link.selected?.audioEnabled || false, link.selected?.desktopOptions?.audio?.automatic || false)
                }
                C.Label {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: link.selected?.audioError || ""
                    visible: !!text
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true && (link.selected?.allowed || []).includes("settings")
                C.Label { text: qsTr("Sincronización de Niebla"); font.weight: Font.DemiBold }
                Repeater {
                    model: link.settingCategories
                    SettingRow {
                        required property var modelData
                        title: modelData.name
                        toggle: true
                        value: (link.selected?.settingsCategories || []).includes(modelData.key)
                        onSwitched: allowed => {
                            let categories = (link.selected?.settingsCategories || []).filter(key => key !== modelData.key);
                            if (allowed) categories.push(modelData.key);
                            link.settingsOptions(categories, link.selected?.settingsAuto || false);
                        }
                    }
                }
                SettingRow {
                    title: qsTr("Sincronización automática")
                    detail: qsTr("Solo las categorías seleccionadas en ambos equipos")
                    toggle: true
                    value: link.selected?.settingsAuto || false
                    onSwitched: enabled => link.settingsOptions(link.selected?.settingsCategories || [], enabled)
                }
                C.Button {
                    text: qsTr("Sincronizar ahora")
                    enabled: link.selected?.status === "online" && !link.selected.busy
                             && (link.selected?.settingsCategories || []).length > 0
                    onClicked: {
                        manualSettings.peer = link.selectedId;
                        manualSettings.available = link.selected.settingsCategories.slice();
                        manualSettings.categories = manualSettings.available.slice();
                        manualSettings.open();
                    }
                }
                Repeater {
                    model: Object.keys(link.selected?.settingsConflicts || {})
                    SettingRow {
                        required property string modelData
                        title: link.settingCategories.find(category => category.key === modelData)?.name || modelData
                        detail: qsTr("Ambos equipos tienen valores diferentes")
                        action: qsTr("Resolver")
                        onActivated: {
                            settingConflict.peer = link.selectedId;
                            settingConflict.category = modelData;
                            settingConflict.values = link.selected.settingsConflicts[modelData];
                            settingConflict.open();
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true && (link.selected?.allowed || []).includes("projects")
                C.Label { text: qsTr("Continuidad de proyectos"); font.weight: Font.DemiBold }
                C.Label {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: qsTr("Asocia las carpetas correspondientes con el mismo nombre en ambos equipos. La sincronización se inicia manualmente.")
                }
                C.Button {
                    text: qsTr("Compartir proyecto")
                    onClicked: {
                        shareProject.peer = link.selectedId;
                        shareProject.folder = "";
                        projectAlias.clear();
                        shareProject.paths = link.settings.linkProjects();
                        shareProject.open();
                    }
                }
                Repeater {
                    model: link.selected?.sharedProjects || []
                    ColumnLayout {
                        id: projectRow
                        required property var modelData
                        Layout.fillWidth: true
                        C.Label { text: projectRow.modelData.name; textFormat: Text.PlainText; font.weight: Font.DemiBold }
                        C.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: projectRow.modelData.path }
                        SettingRow {
                            title: qsTr("Límites de sincronización")
                            detail: (projectRow.modelData.limits?.files || 1000) + qsTr(" archivos · ")
                                    + Math.round((projectRow.modelData.limits?.totalBytes || 2147483648) / 1048576) + " MiB"
                            action: qsTr("Editar")
                            onActivated: {
                                projectLimits.peer = link.selectedId;
                                projectLimits.project = projectRow.modelData.name;
                                projectFiles.value = projectRow.modelData.limits?.files || 1000;
                                projectMiB.value = Math.round((projectRow.modelData.limits?.totalBytes || 2147483648) / 1048576);
                                projectLimits.open();
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            C.Button {
                                text: qsTr("Sincronizar")
                                enabled: link.selected?.status === "online" && !link.selected.busy
                                onClicked: link.act("syncProject", link.selectedId, projectRow.modelData.name)
                            }
                            C.Button {
                                text: qsTr("Abrir allí")
                                enabled: link.selected?.status === "online" && !link.selected.busy
                                onClicked: link.act("openProject", link.selectedId, projectRow.modelData.name)
                            }
                            C.Button {
                                text: qsTr("Dejar de compartir")
                                onClicked: link.act("unshareProject", link.selectedId, projectRow.modelData.name)
                            }
                        }
                        Repeater {
                            model: Object.keys(link.selected?.projectConflicts?.[projectRow.modelData.name] || {})
                            SettingRow {
                                required property string modelData
                                title: modelData
                                detail: qsTr("Versiones distintas o archivo ausente")
                                action: qsTr("Resolver")
                                onActivated: {
                                    projectConflict.peer = link.selectedId;
                                    projectConflict.project = projectRow.modelData.name;
                                    projectConflict.file = modelData;
                                    projectConflict.values = link.selected.projectConflicts[projectRow.modelData.name][modelData];
                                    projectConflict.open();
                                }
                            }
                        }
                    }
                }
            }
            C.Label {
                Layout.fillWidth: true
                visible: !!text
                text: link.notice || link.selected?.event || ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }

            C.Label {
                visible: link.selected?.paired === true
                text: qsTr("Monitorización remota")
                font.weight: Font.DemiBold
            }
            C.Label {
                Layout.fillWidth: true
                visible: link.selected?.status === "online" && Object.keys(link.selected.metrics).length === 0
                text: qsTr("El otro equipo debe autorizar la consulta de métricas.")
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                visible: link.selected?.paired === true
                Control.HardwareMetric {
                    Layout.fillWidth: true
                    name: qsTr("CPU"); symbol: "cpu-symbolic"; tint: "#c3a0f3"
                    value: link.reading("cpu")
                }
                Control.HardwareMetric {
                    Layout.fillWidth: true
                    name: qsTr("RAM"); symbol: "memory-symbolic"; tint: "#a6bffd"
                    value: link.reading("ram")
                }
                Control.HardwareMetric {
                    Layout.fillWidth: true
                    name: qsTr("GPU"); symbol: "video-display-symbolic"; tint: "#a9dbce"
                    value: link.reading("gpu")
                }
            }
        }
    }

    C.Dialog {
        id: manualSettings
        property string peer
        property var available: []
        property var categories: []
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(430, parent.width - 36)
        modal: true
        title: qsTr("Seleccionar ajustes para sincronizar")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: {
            if (categories.length) link.act("syncSettings", peer, JSON.stringify(categories));
        }
        ColumnLayout {
            anchors.fill: parent
            Repeater {
                model: link.settingCategories.filter(category => manualSettings.available.includes(category.key))
                C.CheckBox {
                    required property var modelData
                    text: modelData.name
                    checked: manualSettings.categories.includes(modelData.key)
                    onToggled: {
                        let selected = manualSettings.categories.filter(key => key !== modelData.key);
                        if (checked) selected.push(modelData.key);
                        manualSettings.categories = selected;
                    }
                }
            }
        }
    }

    C.Dialog {
        id: shareProject
        property string peer
        property string folder
        property var paths: []
        function choose(path) {
            folder = path;
            if (!projectAlias.text.length) projectAlias.text = path.split("/").pop();
        }
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(520, parent.width - 36)
        modal: true
        title: qsTr("Compartir proyecto con este equipo")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("shareProject", peer, JSON.stringify({project: projectAlias.text.trim(), path: folder}))
        ColumnLayout {
            anchors.fill: parent
            C.ComboBox {
                Layout.fillWidth: true
                model: shareProject.paths
                currentIndex: -1
                displayText: currentIndex < 0 ? qsTr("Selecciona un proyecto registrado") : currentText
                onActivated: shareProject.choose(currentText)
            }
            C.Button { text: qsTr("Elegir otra carpeta…"); onClicked: projectFolder.open() }
            C.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: shareProject.folder }
            C.TextField { id: projectAlias; Layout.fillWidth: true; placeholderText: qsTr("Nombre común en ambos equipos") }
            C.Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("El equipo autorizado podrá leer y actualizar archivos de esta carpeta. Los archivos conflictivos conservan una copia previa.")
            }
        }
    }
    FolderDialog {
        id: projectFolder
        title: qsTr("Seleccionar carpeta de proyecto")
        onAccepted: shareProject.choose(link.settings.localPath(selectedFolder))
    }
    C.Dialog {
        id: projectLimits
        property string peer
        property string project
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 36)
        modal: true
        title: qsTr("Límites del proyecto")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("projectLimits", peer, JSON.stringify({project: project,
            limits: {files: projectFiles.value, totalBytes: projectMiB.value * 1048576}}))
        ColumnLayout {
            anchors.fill: parent
            C.Label { Layout.fillWidth: true; text: qsTr("Cantidad máxima de archivos") }
            C.SpinBox { id: projectFiles; Layout.fillWidth: true; from: 1; to: 5000; value: 1000; editable: true }
            C.Label { Layout.fillWidth: true; text: qsTr("Tamaño total máximo (MiB)") }
            C.SpinBox { id: projectMiB; Layout.fillWidth: true; from: 1; to: 8192; value: 2048; editable: true }
            C.Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("La sincronización respeta el límite menor de ambos equipos. Cada archivo admite hasta 512 MiB.")
            }
        }
    }
    C.Dialog {
        id: projectConflict
        property string peer
        property string project
        property string file
        property var values: ({})
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(500, parent.width - 36)
        modal: true
        title: qsTr("Resolver archivo de proyecto")
        function description(item) {
            return item ? item.size + qsTr(" bytes · SHA-256 ") + item.digest.slice(0, 12) : qsTr("Archivo ausente");
        }
        ColumnLayout {
            anchors.fill: parent
            C.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: projectConflict.file }
            C.Label { text: qsTr("Este equipo: ") + projectConflict.description(projectConflict.values.local) }
            C.Label { text: qsTr("Otro equipo: ") + projectConflict.description(projectConflict.values.remote) }
            RowLayout {
                C.Button {
                    text: qsTr("Conservar este equipo")
                    enabled: !!projectConflict.values.local
                    onClicked: {
                        link.act("resolveProject", projectConflict.peer, JSON.stringify({project: projectConflict.project,
                            path: projectConflict.file, choice: "local", local: projectConflict.values.local, remote: projectConflict.values.remote}));
                        projectConflict.close();
                    }
                }
                C.Button {
                    text: qsTr("Usar el otro equipo")
                    enabled: !!projectConflict.values.remote
                    onClicked: {
                        link.act("resolveProject", projectConflict.peer, JSON.stringify({project: projectConflict.project,
                            path: projectConflict.file, choice: "remote", local: projectConflict.values.local, remote: projectConflict.values.remote}));
                        projectConflict.close();
                    }
                }
                C.Button { text: qsTr("Cancelar"); onClicked: projectConflict.close() }
            }
        }
    }

    C.Dialog {
        id: remoteNetwork
        modal: true
        anchors.centerIn: parent
        width: Math.min(link.width, 480)
        title: qsTr("Conexiones por Internet")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onOpened: {
            const options = link.state.remoteNetwork?.options || {};
            directRemote.checked = options.direct || false;
            directPort.text = String(options.port || 42773);
            relayHost.text = options.relayHost || "";
            relayPort.text = String(options.relayPort || 4433);
            relayChannel.text = options.channel || "";
            relayWss.checked = options.relayMode === "wss";
        }
        onAccepted: link.act("remoteNetwork", "", JSON.stringify({
            direct: directRemote.checked, port: Number(directPort.text),
            relayHost: relayHost.text, relayPort: Number(relayPort.text), channel: relayChannel.text,
            relayMode: relayWss.checked ? "wss" : "tcp"
        }))
        ColumnLayout {
            width: parent.width
            C.CheckBox { id: directRemote; text: qsTr("Permitir escucha directa por Internet") }
            C.TextField { id: directPort; Layout.fillWidth: true; placeholderText: qsTr("Puerto directo") }
            C.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("El servidor de retransmisión debe usar un certificado TLS válido. Introduce el mismo canal aleatorio en el teléfono y en este equipo.")
            }
            C.CheckBox { id: relayWss; text: qsTr("Retransmisor por WebSocket (Vercel)"); onToggled: if (checked) relayPort.text = "443" }
            C.TextField { id: relayHost; Layout.fillWidth: true; placeholderText: qsTr("Servidor de retransmisión") }
            C.TextField { id: relayPort; Layout.fillWidth: true; placeholderText: qsTr("Puerto del servidor") }
            C.TextField { id: relayChannel; Layout.fillWidth: true; placeholderText: qsTr("Canal hexadecimal de 64 caracteres") }
        }
    }

    C.Dialog {
        id: mobilePair
        modal: true
        anchors.centerIn: parent
        width: Math.min(link.width, 480)
        title: qsTr("Emparejar teléfono")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onOpened: { mobileName.text = ""; mobileCode.text = ""; mobileCert.text = ""; }
        onAccepted: link.act("remotePair", mobileCode.text.replace(/[-\s]/g, "").toUpperCase(),
                             JSON.stringify({name: mobileName.text, certificate: mobileCert.text}))
        ColumnLayout {
            width: parent.width
            C.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("Comprueba el código completo en Niebla Remote y pega el certificado público del teléfono. Después habilita los permisos del equipo.")
            }
            C.TextField { id: mobileName; Layout.fillWidth: true; placeholderText: qsTr("Nombre del teléfono") }
            C.TextField { id: mobileCode; Layout.fillWidth: true; placeholderText: qsTr("Código SHA-256 de 52 caracteres") }
            C.TextArea { id: mobileCert; Layout.fillWidth: true; Layout.preferredHeight: 120; placeholderText: qsTr("Certificado público PEM"); wrapMode: Text.WrapAnywhere }
        }
    }

    C.Dialog {
        id: inputPermission
        property string peer
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 36)
        modal: true
        title: qsTr("Autorizar periféricos compartidos")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("allow", peer, "input")
        C.Label {
            width: parent.width; wrapMode: Text.Wrap
            text: qsTr("Este equipo podrá controlar tu puntero y teclado cuando habilites la función y Wayland autorice la sesión. Puedes revocar el permiso y recuperar el control local.")
        }
    }
    C.Dialog {
        id: audioDialog
        property string peer
        property bool activate
        property bool automatic
        property string mode: "all"
        property var selectedApps: []
        property var apps: []
        function refresh() {
            let available = link.settings.linkAudioApplications();
            selectedApps.forEach(key => {
                if (!available.some(app => app.key === key)) available.push({key: key, name: key});
            });
            apps = available;
        }
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(500, parent.width - 36)
        modal: true
        title: qsTr("Fuente de audio")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("audioOptions", peer, JSON.stringify({enabled: activate || automatic, automatic: automatic,
            mode: mode, applications: selectedApps}))
        ColumnLayout {
            anchors.fill: parent
            C.RadioButton {
                text: qsTr("Toda la reproducción del sistema")
                checked: audioDialog.mode === "all"
                onToggled: if (checked) audioDialog.mode = "all"
            }
            C.RadioButton {
                text: qsTr("Solo aplicaciones seleccionadas")
                checked: audioDialog.mode === "apps"
                onToggled: if (checked) audioDialog.mode = "apps"
            }
            C.CheckBox { text: qsTr("Activar automáticamente con este equipo"); checked: audioDialog.automatic;
                onToggled: audioDialog.automatic = checked }
            C.Button { visible: audioDialog.mode === "apps"; text: qsTr("Actualizar aplicaciones"); onClicked: audioDialog.refresh() }
            C.ScrollView {
                visible: audioDialog.mode === "apps"
                Layout.fillWidth: true; Layout.preferredHeight: 160
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    Repeater {
                        model: audioDialog.apps
                        C.CheckBox {
                            required property var modelData
                            text: modelData.name
                            checked: audioDialog.selectedApps.includes(modelData.key)
                            onToggled: {
                                let values = audioDialog.selectedApps.filter(key => key !== modelData.key);
                                if (checked) values.push(modelData.key);
                                audioDialog.selectedApps = values;
                            }
                        }
                    }
                    C.Label { visible: audioDialog.apps.length === 0; text: qsTr("Inicia la reproducción de las aplicaciones que quieras compartir."); wrapMode: Text.Wrap }
                }
            }
            C.Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("El sonido local se mantiene en tu salida seleccionada y el audio remoto se mezcla aparte. Al cerrar la sesión se restauran las conexiones de audio.")
            }
        }
    }
    C.Dialog {
        id: terminalPermission
        property string peer
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 36)
        modal: true
        title: qsTr("Autorizar terminal remota")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("allow", peer, "terminal")
        C.Label {
            width: parent.width
            wrapMode: Text.Wrap
            text: qsTr("Este equipo podrá ejecutar comandos, leer y modificar archivos accesibles para tu usuario. Puedes revocar el permiso y cerrar su sesión en cualquier momento.")
        }
    }

    C.Dialog {
        id: settingConflict
        property string peer
        property string category
        property var values: ({})
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(560, parent.width - 36)
        modal: true
        title: qsTr("Resolver ajustes diferentes")
        ColumnLayout {
            anchors.fill: parent
            C.Label { text: qsTr("Este equipo"); font.weight: Font.DemiBold }
            C.ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: 110
                C.TextArea { readOnly: true; wrapMode: Text.Wrap; text: JSON.stringify(settingConflict.values.local, null, 2) || "" }
            }
            C.Label { text: qsTr("Otro equipo"); font.weight: Font.DemiBold }
            C.ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: 110
                C.TextArea { readOnly: true; wrapMode: Text.Wrap; text: JSON.stringify(settingConflict.values.remote, null, 2) || "" }
            }
            RowLayout {
                C.Button {
                    text: qsTr("Conservar este equipo")
                    onClicked: {
                        link.act("resolveSettings", settingConflict.peer, JSON.stringify({category: settingConflict.category, choice: "local",
                            local: settingConflict.values.local, remote: settingConflict.values.remote}));
                        settingConflict.close();
                    }
                }
                C.Button {
                    text: qsTr("Usar el otro equipo")
                    onClicked: {
                        link.act("resolveSettings", settingConflict.peer, JSON.stringify({category: settingConflict.category, choice: "remote",
                            local: settingConflict.values.local, remote: settingConflict.values.remote}));
                        settingConflict.close();
                    }
                }
                C.Button { text: qsTr("Cancelar"); onClicked: settingConflict.close() }
            }
        }
    }

    C.Dialog {
        id: pairing
        property string peer
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(480, parent.width - 36)
        modal: true
        title: qsTr("Verificar identidad")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("pair", peer, peerCode.text)
        onClosed: peerCode.clear()
        ColumnLayout {
            anchors.fill: parent
            C.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("Escribe el código que aparece en Niebla Link en el otro equipo. Confirma también el código de este equipo desde allí.")
            }
            C.TextField {
                id: peerCode
                Layout.fillWidth: true
                placeholderText: qsTr("Código del otro equipo")
                Accessible.name: placeholderText
                maximumLength: 70
                font.family: "monospace"
            }
        }
    }

    C.Dialog {
        id: forgetting
        property string peer
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        modal: true
        title: qsTr("Olvidar equipo")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("forget", peer)
        C.Label { text: qsTr("Se revocarán todos los permisos de este equipo.") }
    }

    C.Dialog {
        id: clipPreview
        property string peer
        property string preview
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(480, parent.width - 36)
        modal: true
        title: qsTr("Revisar el texto antes de enviarlo")
        standardButtons: C.Dialog.Ok | C.Dialog.Cancel
        onAccepted: link.act("sendText", peer, preview)
        onClosed: preview = ""
        C.ScrollView {
            implicitHeight: 170
            C.TextArea {
                readOnly: true
                text: clipPreview.preview
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
            }
        }
    }

    FileDialog {
        id: files
        property string peer
        title: qsTr("Selecciona un archivo para enviar")
        onAccepted: link.act("sendFile", peer, link.settings.localPath(selectedFile))
    }
}
