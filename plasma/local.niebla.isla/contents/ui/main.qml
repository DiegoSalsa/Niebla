import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import org.kde.plasma.plasmoid
import org.kde.kirigami as Kirigami
import org.kde.notificationmanager as Notifications
import org.kde.plasma.private.mpris as Mpris
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: clock
    switchWidth: 350; switchHeight: 325
    readonly property var locale: Qt.locale("es_CL")
    property date now: new Date()
    property date month: new Date(now.getFullYear(), now.getMonth(), 1)
    readonly property var state: parse(system.properties.State)
    readonly property var activity: parse(system.properties.Activity)
    readonly property var player: players.currentPlayer
    readonly property bool listening: Plasmoid.configuration.ActivitiesEnabled
    readonly property var build: parse(system.properties.Build)
    readonly property string palettePhase: parse(system.properties.Ambient).phase || "night"
    readonly property color capsuleTint: ({dawn:"#81566f",day:"#485981",dusk:"#775184",night:"#655185"})[palettePhase] || "#655185"
    readonly property bool buildActive: listening && (build.count ?? 0) > 0
    readonly property bool showBuild: buildActive && !eventVisible
    readonly property bool jobActive: listening && jobs.activeJobsCount > 0
    readonly property double expires: listening ? (state.timerEnd || 0) : 0
    readonly property bool eventVisible: listening && life.running
    readonly property bool hasActivity: eventVisible || buildActive || jobActive || expires > 0
    property var card: ({})
    property double lastStamp: 0
    property real activityWidth: hasActivity ? 156 : 0
    Behavior on activityWidth { NumberAnimation { duration: 260; easing.type: Easing.InOutCubic } }
    Layout.minimumWidth: Math.max(188, clockMetrics.width + 22) + activityWidth
    Layout.preferredWidth: Layout.minimumWidth
    TextMetrics { id: clockMetrics; text: clock.timeLabel; font.pixelSize: 20 }
    readonly property var glyphs: ({
        power: "battery-symbolic", brightness: "display-brightness-symbolic",
        volume: "audio-volume-high-symbolic", development: "applications-development-symbolic",
        download: "folder-download-symbolic", timer: "chronometer-symbolic", music: "audio-x-generic-symbolic"
    })
    readonly property string art: eventVisible && card.kind === "music" ? String(card.cover || "") : ""
    readonly property string glyph: eventVisible ? (glyphs[card.kind] || "dialog-information-symbolic") : showBuild ? glyphs.development : jobActive ? glyphs.download : glyphs.timer
    readonly property string timeLabel: now.toLocaleString(locale, "ddd d MMM  ·  HH:mm").replace(/\./g, "")
    readonly property string titleText: eventVisible ? (card.title || "") : showBuild
        ? (build.percent >= 0 ? qsTr("Proceso · %1 %").arg(build.percent) : qsTr("Proceso en curso"))
        : jobActive ? qsTr("Descarga en curso") : remaining()
    readonly property string detailText: eventVisible ? (card.detail || "") : showBuild ? build.title : jobActive ? jobs.jobsPercentage + " %" : qsTr("Temporizador activo")

    function parse(value) {
        try { return JSON.parse(value || "{}"); }
        catch (error) { return {}; }
    }
    function lease() {
        DBus.SessionBus.asyncCall({service: "org.niebla.Sistema", path: "/org/niebla/Sistema",
                                   iface: "org.niebla.Sistema", member: "Lease", arguments: []},
                                   function() {}, function() {});
    }
    function showCard(value) {
        if (!listening)
            return;
        card = value;
        life.restart();
    }
    function song() {
        if (player?.playbackStatus === Mpris.PlaybackStatus.Playing && player?.track)
            showCard({title: player.track, detail: player.artist, kind: "music", cover: player.artUrl});
    }
    function remaining() {
        const seconds = Math.max(0, Math.ceil(expires - now.getTime() / 1000));
        return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
    }
    onActivityChanged: {
        if (activity.stamp && activity.stamp !== lastStamp && Date.now() - activity.stamp < 12000) {
            lastStamp = activity.stamp;
            showCard(activity);
        }
    }
    onPlayerChanged: song()
    onListeningChanged: { if (!listening) life.stop(); }
    DBus.Properties { id: system; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
    Mpris.Mpris2Model { id: players }
    Connections {
        target: clock.player ?? null
        function onTrackChanged() { clock.song(); }
    }
    Notifications.Notifications { id: jobs; showNotifications: false; showJobs: true }
    Timer { interval: 6500; repeat: true; running: clock.listening; triggeredOnStart: true; onTriggered: clock.lease() }
    Timer { interval: clock.expires > 0 ? 1000 : 10000; repeat: true; running: true; onTriggered: clock.now = new Date() }
    Timer { id: life; interval: 6500 }

    compactRepresentation: Controls.AbstractButton {
        id: capsule
        implicitWidth: Math.max(188, clockMetrics.width + 22) + clock.activityWidth
        implicitHeight: 30
        text: clock.timeLabel
        Accessible.description: clock.hasActivity ? clock.titleText : qsTr("Abrir calendario")
        background: Item {}
        contentItem: RowLayout {
            spacing: 0
            Text {
                id: clockLabel
                Layout.fillWidth: true
                text: clock.timeLabel
                color: ({dawn:"#ffe4d9",day:"#e7f2ff",dusk:"#f8deff",night:"#f5ecfe"})[clock.palettePhase] || "#f5ecfe"
                font.pixelSize: 20
                Behavior on color { ColorAnimation { duration: 280 } }
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            }
            Rectangle {
                Layout.preferredWidth: clock.activityWidth
                Layout.fillHeight: true
                visible: clock.activityWidth > 0
                opacity: clock.hasActivity ? 1 : 0
                clip: true; radius: height / 2; color: clock.capsuleTint
                Behavior on color { ColorAnimation { duration: 260 } }
                Behavior on opacity { NumberAnimation { duration: 195 } }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 6
                    Kirigami.Icon { visible: !clock.art; Layout.preferredWidth: 15; Layout.preferredHeight: 15; source: clock.glyph; isMask: true; color: "#ead5fb" }
                    Image { visible: !!clock.art; Layout.preferredWidth: 20; Layout.preferredHeight: 20;
                            source: clock.art; sourceSize: Qt.size(48, 48); fillMode: Image.PreserveAspectCrop; asynchronous: true }
                    Text {
                        Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText
                        color: "#fbf1ff"; font.pixelSize: 11; font.weight: Font.DemiBold; text: clock.titleText
                    }
                }
            }
        }
        onClicked: {
            if (!clock.expanded)
                clock.month = new Date(clock.now.getFullYear(), clock.now.getMonth(), 1);
            clock.expanded = !clock.expanded;
        }
    }

    fullRepresentation: ColumnLayout {
        Layout.minimumWidth: 302; Layout.preferredWidth: 330
        Layout.minimumHeight: 274; Layout.preferredHeight: clock.showBuild ? 360 : clock.hasActivity ? 335 : 281
        spacing: 4
        Rectangle {
            visible: clock.hasActivity; Layout.fillWidth: true; Layout.margins: 9; implicitHeight: 53; radius: 12; color: "#774c3b65"
            RowLayout {
                anchors.fill: parent; anchors.margins: 8
                Kirigami.Icon { visible: !clock.art; Layout.preferredWidth: 25; Layout.preferredHeight: 25; source: clock.glyph; isMask: true; color: "#e5ccfb" }
                Image { visible: !!clock.art; Layout.preferredWidth: 36; Layout.preferredHeight: 36;
                        source: clock.art; sourceSize: Qt.size(72, 72); fillMode: Image.PreserveAspectCrop; asynchronous: true }
                ColumnLayout {
                    Layout.fillWidth: true
                    Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; text: clock.titleText; color: "#fff4ff"; font.weight: Font.DemiBold }
                    Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; text: clock.detailText; color: "#d7c1e7" }
                }
            }
        }
        Controls.ProgressBar {
            visible: clock.showBuild
            Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
            from: 0; to: 100; value: Math.max(0, clock.build.percent ?? 0)
            indeterminate: visible && (clock.build.percent ?? -1) < 0
            Accessible.name: qsTr("Progreso del proceso")
        }
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 9; Layout.rightMargin: 9
            Controls.ToolButton { text: "‹"; Accessible.name: qsTr("Mes anterior"); onClicked: clock.month = new Date(clock.month.getFullYear(), clock.month.getMonth()-1, 1) }
            Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: clock.month.toLocaleDateString(clock.locale, "MMMM yyyy"); color: "#f1e4fc"; font.weight: Font.DemiBold }
            Controls.ToolButton { text: "›"; Accessible.name: qsTr("Mes siguiente"); onClicked: clock.month = new Date(clock.month.getFullYear(), clock.month.getMonth()+1, 1) }
        }
        Controls.DayOfWeekRow { Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 10; locale: clock.locale }
        Controls.MonthGrid {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 154; Layout.margins: 9
            month: clock.month.getMonth(); year: clock.month.getFullYear(); locale: clock.locale
            delegate: Item {
                required property var model
                Rectangle {
                    anchors.centerIn: parent; width: 24; height: 24; radius: 12
                    visible: model.today; color: "#9b75bf"
                }
                Text { anchors.centerIn: parent; text: model.day; color: model.today ? "#1d1429" : "#f0def9"; opacity: model.month === clock.month.getMonth() ? 1 : 0.37 }
            }
        }
    }
}
