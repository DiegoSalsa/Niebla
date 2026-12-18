// SPDX-License-Identifier: MIT
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes

Item {
    id: scene
    required property real seconds
    required property vector2d imageScale
    required property date localTime
    required property real twilight
    required property real darkness
    required property real dawn
    required property real rain
    required property real cloud
    required property bool fog
    required property bool latitudeSouth
    required property bool moving
    readonly property real phase: ((localTime.getTime() - Date.UTC(2000, 0, 6, 18, 14)) / 86400000 / 29.530588853 % 1 + 1) % 1
    readonly property real illumination: (1 - Math.cos(phase * 2 * Math.PI)) / 2
    readonly property real phaseSide: (phase < 0.5 ? 1 : -1) * (latitudeSouth ? -1 : 1)
    readonly property real photoWidth: width / Math.max(0.001, imageScale.x)
    readonly property real lights: Math.min(1, darkness + twilight * 0.58)
    readonly property real fogStrength: Math.max(fog ? 0.76 : 0, dawn * 0.48)
    clip: true

    function sx(u) { return width * (0.5 + (u - 0.5) / Math.max(0.001, imageScale.x)); }
    function sy(v) { return height * (0.5 + (v - 0.5) / Math.max(0.001, imageScale.y)); }
    function fraction(t) { return t - Math.floor(t); }

    // Sample points anchored to the buildings in the photograph.
    readonly property var windows: [
        [0.333,0.574],[0.347,0.571],[0.369,0.549],[0.411,0.516],[0.418,0.535],
        [0.439,0.530],[0.454,0.499],[0.459,0.519],[0.472,0.549],[0.486,0.546],
        [0.505,0.560],[0.519,0.535],[0.534,0.513],[0.540,0.528],[0.552,0.550],
        [0.562,0.506],[0.573,0.524],[0.589,0.549],[0.605,0.517],[0.616,0.525],
        [0.634,0.503],[0.654,0.521],[0.672,0.494],[0.682,0.517],[0.698,0.479],
        [0.707,0.511],[0.719,0.510],[0.732,0.489],[0.745,0.523],[0.757,0.499]
    ]

    Repeater {
        model: scene.lights > 0 ? scene.windows : []
        delegate: Rectangle {
            required property var modelData
            required property int index
            width: Math.max(1.3, scene.photoWidth * 0.00105)
            height: width
            radius: width / 2
            x: scene.sx(modelData[0])
            y: scene.sy(modelData[1])
            color: index % 3 === 0 ? "#eaba91" : "#aabdff"
            opacity: Math.max(0, (scene.lights - (index * 7 % 13) * 0.035)) * (index % 3 === 0 ? 0.76 : 0.55)
            Behavior on opacity { enabled: scene.moving; NumberAnimation { duration: 900 } }
        }
    }

    Repeater {
        model: scene.darkness > 0.1 ? 60 : 0
        delegate: Rectangle {
            required property int index
            readonly property real u: 0.074 + 0.668 * scene.fraction((index + 1) * 0.61803399)
            readonly property real roof: 0.04 + Math.max(0, u - 0.34) * 0.48
            readonly property real v: roof + (0.365 - roof) * scene.fraction((index + 2) * 0.75487766)
            width: Math.max(0.85, scene.photoWidth * (index % 9 === 0 ? 0.0013 : 0.00072))
            height: width
            radius: width / 2
            x: scene.sx(u) - width / 2
            y: scene.sy(v) - height / 2
            color: index % 4 === 0 ? "#cbdcff" : "#f4edff"
            opacity: scene.darkness * (1 - scene.cloud * 0.39) * (1 - scene.rain * 0.38)
                    * (index % 9 === 0 ? 0.71 : 0.21 + (index % 5) * 0.069)
        }
    }

    Item {
        id: moon
        visible: scene.darkness > 0.1 && scene.illumination > 0.018
        readonly property real diameter: Math.max(15, scene.photoWidth * 0.025)
        x: scene.sx(0.418) - diameter / 2
        y: scene.sy(0.159) - diameter / 2
        width: diameter; height: diameter
        opacity: scene.darkness * (1 - scene.cloud * 0.46) * (1 - scene.rain * 0.42)
        Rectangle {
            anchors.centerIn: parent
            width: moon.width * 1.46
            height: width
            radius: width / 2
            visible: scene.illumination > 0.30
            color: "#c8c2ff"
            opacity: 0.07 * scene.illumination
        }
        Shape {
            width: 32; height: 32
            transformOrigin: Item.TopLeft
            transform: Scale { xScale: scene.phaseSide * moon.width / 32; yScale: moon.height / 32; origin.x: 16 }
            x: (moon.width - 32) / 2
            ShapePath {
                id: litHalf
                readonly property real terminator: 16 + 21.33 * Math.cos(scene.phase * 2 * Math.PI)
                startX: 16; startY: 0
                fillColor: "#e6d9fa"
                strokeColor: "transparent"
                PathCubic { x: 16; y: 32; control1X: 37.33; control1Y: 0; control2X: 37.33; control2Y: 32 }
                PathCubic { x: 16; y: 0; control1X: litHalf.terminator; control1Y: 32; control2X: litHalf.terminator; control2Y: 0 }
            }
        }
    }

    // Thin mist at the horizon, separate from the water and foreground.
    Loader {
        active: scene.fogStrength > 0
        x: scene.sx(0.04)
        y: scene.sy(0.40)
        width: scene.sx(0.79) - x
        height: scene.sy(0.61) - y
        sourceComponent: ShaderEffect {
            property real timeSeconds: scene.seconds
            opacity: scene.fogStrength * 0.67
            fragmentShader: "niebla.frag.qsb"
        }
    }

    Loader {
        anchors.fill: parent
        active: scene.rain > 0
        sourceComponent: Item {
            opacity: Math.min(1, 0.32 + scene.rain * 0.68)
            Repeater {
                model: 40
                delegate: Rectangle {
                    id: drop
                    required property int index
                    readonly property real fall: scene.fraction(scene.seconds * (0.28 + (index % 7) * 0.031)
                                                                   + index * 0.61803399)
                    readonly property real seed: scene.fraction(index * 0.75487766 + 0.067)
                    x: (seed - fall * 0.04) * scene.width
                    y: fall * (scene.height + height) - height
                    width: 1.0 + (index % 4) * 0.25
                    height: 12 + (index % 6) * 5
                    radius: width / 2
                    rotation: 12
                    color: index % 5 === 0 ? "#d5e1ff" : "#a2afdd"
                    opacity: (0.05 + (index % 7) * 0.022) * Math.sin(Math.PI * fall)
                }
            }
        }
    }

    Loader {
        objectName: "plane"
        active: scene.moving && scene.rain < 0.45 && scene.seconds >= 82 && scene.seconds < 100
        sourceComponent: Item {
            readonly property real progress: (scene.seconds - 82) / 18
            x: scene.sx(0.14 + 0.50 * progress)
            y: scene.sy(0.282 - 0.05 * progress)
            width: 17; height: 9
            opacity: Math.max(0, Math.min(1, progress * 8, (1 - progress) * 8)) * (1 - scene.cloud * 0.45)
            Shape {
                anchors.fill: parent
                ShapePath {
                    fillColor: "#283452"
                    strokeColor: "transparent"
                    startX: 0; startY: 4
                    PathLine { x: 5; y: 3 }
                    PathLine { x: 7; y: 0 }
                    PathLine { x: 9; y: 0 }
                    PathLine { x: 9; y: 3 }
                    PathLine { x: 17; y: 4 }
                    PathLine { x: 16; y: 5 }
                    PathLine { x: 10; y: 5 }
                    PathLine { x: 8; y: 9 }
                    PathLine { x: 7; y: 9 }
                    PathLine { x: 7; y: 5 }
                    PathLine { x: 1; y: 5 }
                    PathLine { x: 0; y: 4 }
                }
            }
            Rectangle { x: 2; y: 4; width: 2; height: 2; radius: 1; color: "#ffa4a2"; visible: scene.darkness > 0.5 }
            Rectangle { x: 15; y: 4; width: 2; height: 2; radius: 1; color: "#e3e0ff"; visible: scene.darkness > 0.5 && scene.fraction(scene.seconds / 1.4) < 0.19 }
        }
    }
}
