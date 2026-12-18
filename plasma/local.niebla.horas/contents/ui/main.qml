pragma ComponentBehavior: Bound
import QtQuick
import "solar.js" as Solar
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as PlasmaSupport
import org.kde.plasma.workspace.dbus as DBus
import org.kde.taskmanager as TaskManager
import org.kde.kwindowsystem

WallpaperItem {
    id: wallpaper

    readonly property bool onBattery: power.data["AC Adapter"]?.["Plugged in"] === false
    property bool receivedShowDesktopEvent: false
    readonly property bool showingDesktop: receivedShowDesktopEvent ? KWindowSystem.showingDesktop
        : (desktopState.properties.showingDesktop ?? KWindowSystem.showingDesktop)
    property int coveringWindows: 0
    readonly property bool running: !(configuration.PauseOnBattery && onBattery)
        && !(configuration.PauseWhenCovered && coveringWindows > 0 && !showingDesktop)
    property int frame: 0
    property date localTime: new Date()
    readonly property vector4d daylight: {
        const weights = Solar.light(localTime, configuration.Schedule,
                                    configuration.Latitude, configuration.Longitude);
        return Qt.vector4d(weights[0], weights[1], weights[2], weights[3]);
    }
    Timer {
        interval: 60000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: wallpaper.localTime = new Date()
    }

    function recount() {
        let count = 0;
        for (let i = 0; i < visibleTasks.count; i++) {
            if (visibleTasks.itemAt(i)?.covers)
                count++;
        }
        coveringWindows = count;
    }

    PlasmaSupport.DataSource {
        id: power
        engine: "powermanagement"
        connectedSources: ["AC Adapter"]
    }
    DBus.Properties {
        id: desktopState
        service: "org.kde.KWin"
        path: "/KWin"
        iface: "org.kde.KWin"
    }
    Connections {
        target: KWindowSystem
        function onShowingDesktopChanged() { wallpaper.receivedShowDesktopEvent = true; }
    }
    TaskManager.VirtualDesktopInfo { id: desks }
    TaskManager.ActivityInfo { id: activities }
    TaskManager.TasksModel {
        id: tasks
        filterByVirtualDesktop: true
        filterByActivity: true
        filterByScreen: screenGeometry.width > 0
        filterMinimized: true
        filterHidden: true
        groupMode: TaskManager.TasksModel.GroupDisabled
        virtualDesktop: desks.currentDesktop
        activity: activities.currentActivity
        screenGeometry: Plasmoid.containment?.screenGeometry ?? Qt.rect(0, 0, 0, 0)
    }
    Repeater {
        id: visibleTasks
        model: tasks
        delegate: Item {
            required property var model
            readonly property bool covers: model.IsMaximized === true || model.IsFullScreen === true
            onCoversChanged: Qt.callLater(wallpaper.recount)
        }
        onItemAdded: Qt.callLater(wallpaper.recount)
        onItemRemoved: Qt.callLater(wallpaper.recount)
    }

    Timer {
        interval: 50
        repeat: true
        running: wallpaper.visible && wallpaper.running && art.status === Image.Ready
        onTriggered: wallpaper.frame = (wallpaper.frame + 1) % 2400
    }
    Rectangle {
        anchors.fill: parent
        color: "#171026"
        visible: art.status !== Image.Ready
    }
    Image {
        id: art
        anchors.fill: parent
        source: "crepusculo.jpg"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        visible: art.status === Image.Ready && reflection.status === ShaderEffect.Error
    }
    ShaderEffect {
        id: reflection
        anchors.fill: parent
        visible: art.status === Image.Ready && status !== ShaderEffect.Error
        property var source: art
        property real phase: wallpaper.frame * 2 * Math.PI / 2400
        property vector2d imageScale: {
            const viewRatio = width / Math.max(height, 1);
            const artRatio = art.sourceSize.width / Math.max(art.sourceSize.height, 1);
            return Qt.vector2d(Math.min(1, viewRatio / Math.max(artRatio, .001)),
                               Math.min(1, artRatio / Math.max(viewRatio, .001)));
        }
        property real dawnLight: wallpaper.daylight.x
        property real dayLight: wallpaper.daylight.y
        property real duskLight: wallpaper.daylight.z
        property real nightLight: wallpaper.daylight.w
        property vector4d wLight: Qt.vector4d(dawnLight, dayLight, duskLight, nightLight)
        Behavior on dawnLight { enabled: wallpaper.running; NumberAnimation { duration: 1600 } }
        Behavior on dayLight { enabled: wallpaper.running; NumberAnimation { duration: 1600 } }
        Behavior on duskLight { enabled: wallpaper.running; NumberAnimation { duration: 1600 } }
        Behavior on nightLight { enabled: wallpaper.running; NumberAnimation { duration: 1600 } }
        fragmentShader: "reflejos.frag.qsb"
    }
    Loader {
        anchors.fill: parent
        active: wallpaper.running && wallpaper.visible && art.status === Image.Ready
                && wallpaper.configuration.ShowSkyLife
        sourceComponent: SkyLife {
            seconds: wallpaper.frame / 20
            imageScale: reflection.imageScale
            dayLight: wallpaper.daylight.x + wallpaper.daylight.y + wallpaper.daylight.z
            nightLight: wallpaper.daylight.w
        }
    }
}
