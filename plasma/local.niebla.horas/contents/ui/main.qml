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
    readonly property bool lockMode: configuration.LockMode
    readonly property var weather: weatherData.item?.forecast ?? ({})
    readonly property string sceneMode: configuration.AtmosphereMode
    readonly property bool heavyRain: sceneMode === "rain" || (sceneMode === "auto" && (weather.rain ?? 0) > 0.60)
    readonly property bool running: !(configuration.PauseOnBattery && onBattery)
        && !(configuration.PauseWhenCovered && !lockMode && coveringWindows > 0 && !showingDesktop)
    property int frame: 0
    property date localTime: new Date()
    readonly property vector4d daylight: {
        const weights = Solar.light(localTime, configuration.Schedule,
                                    configuration.Latitude, configuration.Longitude);
        return Qt.vector4d(weights[0], weights[1], weights[2], weights[3]);
    }
    readonly property string ambient: {
        const weights = daylight;
        const maximum = Math.max(weights.x, weights.y, weights.z, weights.w);
        return weights.w === maximum ? "night" : weights.y === maximum ? "day"
               : weights.z === maximum ? "dusk" : "dawn";
    }
    function publishAmbient() {
        if (!lockMode && visible)
            DBus.SessionBus.asyncCall({service: "org.niebla.Sistema", path: "/org/niebla/Sistema",
                iface: "org.niebla.Sistema", member: "Tint", arguments: [ambient]}, function() {}, function() {});
    }
    onAmbientChanged: publishAmbient()
    Timer { interval: 18000; repeat: true; running: wallpaper.visible && !wallpaper.lockMode;
            triggeredOnStart: true; onTriggered: wallpaper.publishAmbient() }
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
    Loader {
        id: weatherData
        active: !wallpaper.lockMode && wallpaper.sceneMode === "auto" && wallpaper.visible
        sourceComponent: Item {
            readonly property var forecast: {
                try { return JSON.parse(forecastBus.properties.Forecast || "{}"); }
                catch (error) { return {}; }
            }
            DBus.Properties { id: forecastBus; service: "org.niebla.Sistema"; path: "/org/niebla/Sistema"; iface: "org.niebla.Sistema" }
            Timer {
                interval: 18000
                running: true
                triggeredOnStart: true
                repeat: true
                onTriggered: DBus.SessionBus.asyncCall({service: "org.niebla.Sistema", path: "/org/niebla/Sistema",
                    iface: "org.niebla.Sistema", member: "Weather", arguments: []}, function() {}, function() {})
            }
        }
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
        interval: wallpaper.lockMode ? 100 : 50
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
        property real nightLight: wallpaper.daylight.w * (wallpaper.heavyRain ? 0.83 : 1.0)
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
                && !wallpaper.lockMode && wallpaper.configuration.ShowSkyLife
        sourceComponent: SkyLife {
            seconds: wallpaper.frame / 20
            imageScale: reflection.imageScale
            dayLight: wallpaper.heavyRain ? 0 : wallpaper.daylight.x + wallpaper.daylight.y + wallpaper.daylight.z
            nightLight: wallpaper.daylight.w * (wallpaper.heavyRain ? 0.83 : 1.0)
        }
    }
    Loader {
        anchors.fill: parent
        active: art.status === Image.Ready && (wallpaper.lockMode || wallpaper.sceneMode !== "off")
        sourceComponent: Atmosphere {
            seconds: wallpaper.frame / 20
            imageScale: reflection.imageScale
            localTime: wallpaper.localTime
            twilight: wallpaper.daylight.z
            darkness: wallpaper.daylight.w
            dawn: wallpaper.daylight.x
            rain: wallpaper.sceneMode === "rain" ? 0.68 : wallpaper.sceneMode === "auto" ? (wallpaper.weather.rain ?? 0) : 0
            cloud: wallpaper.sceneMode === "auto" ? (wallpaper.weather.cloud ?? 0) / 100 : 0
            fog: wallpaper.sceneMode === "fog" || (wallpaper.sceneMode === "auto" && [45, 48].includes(wallpaper.weather.code))
            latitudeSouth: wallpaper.configuration.Latitude < 0
            moving: !wallpaper.lockMode && wallpaper.running && wallpaper.visible
        }
    }
}
