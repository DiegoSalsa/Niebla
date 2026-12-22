import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.kirigami as Kirigami
import org.kde.notificationmanager as Notifications
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: clock
    switchWidth: 350
    switchHeight: 325
    toolTipMainText: ""
    toolTipSubText: ""

    readonly property var locale: Qt.locale("es_CL")
    property date now: new Date()
    property date month: new Date(now.getFullYear(), now.getMonth(), 1)
    property string page: "calendar"

    readonly property var state: parse(system.properties.State)
    readonly property var activity: parse(system.properties.Activity)
    readonly property var build: parse(system.properties.Build)
    readonly property var codex: parse(system.properties.Codex)
    readonly property var player: players.currentPlayer
    readonly property bool listening: Plasmoid.configuration.ActivitiesEnabled
    readonly property bool paused: player?.playbackStatus === Mpris.PlaybackStatus.Paused
    readonly property bool musicVisible: listening && !!player
        && (player.playbackStatus === Mpris.PlaybackStatus.Playing || paused)
    readonly property string track: player?.track || player?.identity || qsTr("Música")
    readonly property string artist: player?.artist || ""
    readonly property string art: String(player?.artUrl || "")
    readonly property string palettePhase: parse(system.properties.Ambient).phase || "night"
    readonly property color capsuleTint: ({dawn: "#81566f", day: "#485981", dusk: "#775184", night: "#655185"})[palettePhase] || "#655185"
    readonly property color clockInk: ({dawn: "#ffe4d9", day: "#e7f2ff", dusk: "#f8deff", night: "#f5ecfe"})[palettePhase] || "#f5ecfe"
    readonly property double expires: listening ? (state.timerEnd || 0) : 0
    readonly property string timeLabel: now.toLocaleString(locale, "ddd d MMM  ·  HH:mm").replace(/\./g, "")
    readonly property real clockWidth: Math.max(172, clockMetrics.width + 16)
    readonly property real compactWidth: clockWidth + (musicVisible ? 173 : 0) + (cards.length ? 155 : 0)
    readonly property var glyphs: ({
        power: "battery-symbolic", brightness: "display-brightness-symbolic", volume: "audio-volume-high-symbolic",
        development: "applications-development-symbolic", download: "folder-download-symbolic", timer: "chronometer-symbolic"
    })
    readonly property var cards: activities()
    readonly property var head: cards[0] ?? ({})
    property var eventCard: ({})
    property double lastStamp: 0

    Layout.minimumWidth: compactWidth
    Layout.preferredWidth: compactWidth
    TextMetrics { id: clockMetrics; text: clock.timeLabel; font.pixelSize: 20 }

    function parse(value) {
        try { return JSON.parse(value || "{}"); }
        catch (error) { return {}; }
    }

    function lease() {
        DBus.SessionBus.asyncCall({service: "org.niebla.Sistema", path: "/org/niebla/Sistema",
                                   iface: "org.niebla.Sistema", member: "IslandLease", arguments: []},
                                   function() {}, function() {});
    }

    function remaining() {
        const seconds = Math.max(0, Math.ceil(expires - now.getTime() / 1000));
        return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    }

    function activities() {
        if (!listening)
            return [];
        const result = [];
        for (const turn of codex.items ?? []) {
            result.push({
                title: turn.project ? qsTr("Codex · %1").arg(turn.project) : qsTr("Codex"),
                compact: turn.detail ? qsTr("Codex · %1").arg(turn.detail) : qsTr("Codex trabajando"),
                detail: turn.detail || qsTr("Trabajando en la sesión"),
                pulse: true
            });
        }
        for (const job of build.items ?? (build.count > 0 ? [build] : [])) {
            result.push({title: job.title, compact: job.title, detail: qsTr("Proceso en curso"),
                         pulse: true, percent: job.percent});
        }
        if (jobs.activeJobsCount > 0) {
            result.push({title: qsTr("Descargas de KDE"), compact: qsTr("Descargando"),
                         glyph: glyphs.download, percent: jobs.jobsPercentage});
        }
        if (expires > 0) {
            const left = remaining();
            result.push({title: qsTr("Temporizador"), compact: left, detail: left, glyph: glyphs.timer});
        }
        if (life.running) {
            result.push({title: eventCard.title, compact: eventCard.title, detail: eventCard.detail,
                         glyph: glyphs[eventCard.kind] || "dialog-information-symbolic"});
        }
        return result;
    }

    function showPage(name) {
        if (expanded && page === name) {
            expanded = false;
            return;
        }
        if (name === "calendar")
            month = new Date(now.getFullYear(), now.getMonth(), 1);
        page = name;
        expanded = true;
    }

    onActivityChanged: {
        if (listening && activity.stamp && activity.stamp !== lastStamp && Date.now() - activity.stamp < 12000) {
            lastStamp = activity.stamp;
            eventCard = activity;
            life.restart();
        }
    }

    onListeningChanged: {
        if (!listening)
            life.stop();
    }

    onMusicVisibleChanged: {
        if (!musicVisible && page === "music")
            expanded = false;
    }

    onCardsChanged: {
        if (cards.length === 0 && page === "activity")
            expanded = false;
    }

    DBus.Properties { id: system; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
    Mpris.Mpris2Model { id: players }
    Notifications.Notifications { id: jobs; showNotifications: false; showJobs: true }
    Timer { interval: 6500; repeat: true; running: clock.listening; triggeredOnStart: true; onTriggered: clock.lease() }
    Timer { interval: clock.expires > 0 ? 1000 : 10000; repeat: true; running: true; onTriggered: clock.now = new Date() }
    Timer { id: life; interval: 6500 }

    component IslandButton: Controls.AbstractButton {
        id: button
        property color tint: "transparent"
        property string tipTitle: text
        property string tipDetail: ""
        Layout.fillHeight: true
        hoverEnabled: true
        Accessible.name: text

        background: Rectangle {
            radius: height / 2
            color: button.down ? "#735e95" : help.containsMouse || button.activeFocus ? "#5b4a78" : button.tint
            Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
        }

        PlasmaCore.ToolTipArea {
            id: help
            anchors.fill: parent
            active: !clock.expanded
            location: Plasmoid.location
            textFormat: Text.PlainText
            mainText: button.tipTitle
            subText: button.tipDetail
        }
    }

    compactRepresentation: RowLayout {
        implicitWidth: clock.compactWidth
        implicitHeight: 30
        spacing: 5

        IslandButton {
            Layout.preferredWidth: clock.clockWidth
            text: qsTr("Abrir calendario")
            contentItem: Text {
                text: clock.timeLabel
                color: clock.clockInk
                font.pixelSize: 20
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            onClicked: clock.showPage("calendar")
        }

        Rectangle {
            objectName: "islandMusic"
            Layout.preferredWidth: 168
            Layout.fillHeight: true
            visible: clock.musicVisible
            radius: height / 2
            color: Qt.tint(clock.capsuleTint, "#70332a4c")

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 3
                anchors.rightMargin: 4
                spacing: 0

                IslandButton {
                    Layout.fillWidth: true
                    text: qsTr("Abrir controles de música")
                    tipTitle: clock.track
                    tipDetail: clock.artist
                    leftPadding: 4
                    rightPadding: 4
                    topPadding: 0
                    bottomPadding: 0

                    contentItem: RowLayout {
                        spacing: 5
                        AlbumArt {
                            Layout.preferredWidth: 19
                            Layout.preferredHeight: 19
                            source: clock.art
                        }
                        Text {
                            Layout.fillWidth: true
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            text: clock.track
                            color: "#fbf0ff"
                            font.pixelSize: 11
                            font.weight: Font.DemiBold
                        }
                    }

                    onClicked: clock.showPage("music")
                }

                MediaControls { player: clock.player; compact: true }
            }
        }

        IslandButton {
            objectName: "islandActivity"
            Layout.preferredWidth: 150
            visible: clock.cards.length > 0
            tint: clock.capsuleTint
            text: qsTr("Abrir actividad")
            tipTitle: clock.head.title || ""
            tipDetail: clock.head.detail || ""
            leftPadding: 9
            rightPadding: 9
            topPadding: 0
            bottomPadding: 0

            contentItem: RowLayout {
                spacing: 5
                ActivityPulse { visible: clock.head.pulse ?? false }
                Kirigami.Icon {
                    visible: !(clock.head.pulse ?? false)
                    Layout.preferredWidth: 15
                    Layout.preferredHeight: 15
                    source: clock.head.glyph || ""
                    isMask: true
                    color: "#ead5fb"
                }
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    color: "#fbf1ff"
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    text: clock.head.compact || ""
                }
            }

            onClicked: clock.showPage("activity")
        }
    }

    fullRepresentation: ColumnLayout {
        Layout.minimumWidth: 302
        Layout.preferredWidth: 340
        Layout.minimumHeight: implicitHeight
        Layout.preferredHeight: implicitHeight
        spacing: 0

        RowLayout {
            visible: clock.page === "music"
            Layout.fillWidth: true
            Layout.margins: 12
            spacing: 12

            AlbumArt { Layout.preferredWidth: 64; Layout.preferredHeight: 64; source: clock.art }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    text: clock.track
                    color: "#fff3ff"
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                }

                Text {
                    Layout.fillWidth: true
                    visible: text !== ""
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    text: clock.artist
                    color: "#d9c8e8"
                }

                MediaControls { player: clock.player }
            }
        }

        ListView {
            visible: clock.page === "activity"
            Layout.fillWidth: true
            Layout.margins: 9
            Layout.preferredHeight: 68 * Math.max(1, Math.min(4, count))
            model: clock.cards
            spacing: 4
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            Controls.ScrollBar.vertical: Controls.ScrollBar {}

            delegate: Rectangle {
                id: entry
                required property var modelData
                readonly property bool progressing: (modelData.percent ?? -1) >= 0
                width: ListView.view.width
                height: 64
                radius: 12
                color: "#774c3b65"

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 9
                    spacing: 8
                    ActivityPulse { visible: (entry.modelData.pulse ?? false) && clock.expanded }
                    Kirigami.Icon {
                        visible: !(entry.modelData.pulse ?? false)
                        Layout.preferredWidth: 20
                        Layout.preferredHeight: 20
                        source: entry.modelData.glyph || ""
                        isMask: true
                        color: "#e5ccfb"
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            text: entry.modelData.title || ""
                            color: "#fff4ff"
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            maximumLineCount: entry.progressing ? 1 : 2
                            elide: Text.ElideRight
                            textFormat: Text.PlainText
                            text: entry.progressing ? qsTr("%1 %").arg(entry.modelData.percent) : entry.modelData.detail || ""
                            color: "#d7c1e7"
                        }
                        Controls.ProgressBar {
                            visible: entry.progressing
                            Layout.fillWidth: true
                            from: 0
                            to: 100
                            value: Math.max(0, entry.modelData.percent ?? 0)
                            Accessible.name: qsTr("Progreso del proceso")
                        }
                    }
                }
            }
        }

        ColumnLayout {
            visible: clock.page === "calendar"
            Layout.fillWidth: true
            Layout.margins: 9
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                Controls.ToolButton {
                    text: "‹"
                    Accessible.name: qsTr("Mes anterior")
                    onClicked: clock.month = new Date(clock.month.getFullYear(), clock.month.getMonth() - 1, 1)
                }
                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: clock.month.toLocaleDateString(clock.locale, "MMMM yyyy")
                    color: "#f1e4fc"
                    font.weight: Font.DemiBold
                }
                Controls.ToolButton {
                    text: "›"
                    Accessible.name: qsTr("Mes siguiente")
                    onClicked: clock.month = new Date(clock.month.getFullYear(), clock.month.getMonth() + 1, 1)
                }
            }

            Controls.DayOfWeekRow { Layout.fillWidth: true; locale: clock.locale }
            Controls.MonthGrid {
                Layout.fillWidth: true
                Layout.preferredHeight: 154
                month: clock.month.getMonth()
                year: clock.month.getFullYear()
                locale: clock.locale
                delegate: Item {
                    required property var model
                    Rectangle {
                        anchors.centerIn: parent
                        width: 24
                        height: 24
                        radius: 12
                        visible: model.today
                        color: "#9b75bf"
                    }
                    Text {
                        anchors.centerIn: parent
                        text: model.day
                        color: model.today ? "#1d1429" : "#f0def9"
                        opacity: model.month === clock.month.getMonth() ? 1 : 0.37
                    }
                }
            }
        }
    }
}
