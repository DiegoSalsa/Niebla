// SPDX-License-Identifier: MIT
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes

Item {
    id: sky
    required property real seconds
    required property vector2d imageScale
    required property real dayLight
    required property real nightLight
    clip: true

    // Coordinates in the original photograph, below the terrace ceiling and above the hills.
    readonly property var flights: [
        {at: 2, duration: 11, x0: 0.18, x1: 0.65, y: 0.248, count: 5},
        {at: 29, duration: 10, x0: 0.64, x1: 0.18, y: 0.287, count: 3},
        {at: 58, duration: 12, x0: 0.17, x1: 0.66, y: 0.215, count: 5},
        {at: 91, duration: 10, x0: 0.65, x1: 0.18, y: 0.266, count: 4}
    ]
    readonly property var formation: [
        {behind: 0, down: 0, size: 1.0, beat: 0.0},
        {behind: 0.025, down: -0.011, size: 0.82, beat: 1.9},
        {behind: 0.040, down: 0.013, size: 0.89, beat: 4.0},
        {behind: 0.064, down: -0.021, size: 0.73, beat: 0.8},
        {behind: 0.083, down: 0.008, size: 0.68, beat: 3.2}
    ]
    readonly property var meteors: [
        {at: 2, duration: 1.55, x0: 0.25, y0: 0.17, x1: 0.52, y1: 0.28},
        {at: 15, duration: 1.35, x0: 0.60, y0: 0.20, x1: 0.30, y1: 0.32},
        {at: 33, duration: 1.45, x0: 0.19, y0: 0.19, x1: 0.47, y1: 0.26},
        {at: 52, duration: 1.25, x0: 0.58, y0: 0.20, x1: 0.34, y1: 0.31},
        {at: 73, duration: 1.50, x0: 0.26, y0: 0.20, x1: 0.61, y1: 0.29},
        {at: 90, duration: 1.35, x0: 0.56, y0: 0.19, x1: 0.29, y1: 0.27},
        {at: 108, duration: 1.45, x0: 0.23, y0: 0.18, x1: 0.54, y1: 0.29}
    ]

    function eventAt(events) {
        for (const event of events) {
            if (seconds >= event.at && seconds < event.at + event.duration)
                return event;
        }
        return null;
    }
    function mix(a, b, t) { return a + (b - a) * t; }
    function clamp(t) { return Math.max(0, Math.min(1, t)); }
    function fade(t, edge) {
        return Math.min(clamp(t / edge), clamp((1 - t) / edge));
    }
    function screenX(u) { return width * (0.5 + (u - 0.5) / Math.max(0.001, imageScale.x)); }
    function screenY(v) { return height * (0.5 + (v - 0.5) / Math.max(0.001, imageScale.y)); }

    readonly property real photoWidth: width / Math.max(0.001, imageScale.x)
    readonly property real daylightOpacity: clamp((dayLight - 0.5) * 2)
    readonly property real nighttimeOpacity: clamp((nightLight - 0.5) * 2)
    readonly property var flight: daylightOpacity > 0 ? eventAt(flights) : null
    readonly property var meteor: nighttimeOpacity > 0 ? eventAt(meteors) : null
    readonly property real flightProgress: flight ? (seconds - flight.at) / flight.duration : 0
    readonly property real meteorProgress: meteor ? (seconds - meteor.at) / meteor.duration : 0

    Repeater {
        model: sky.flight ? sky.formation.slice(0, sky.flight.count) : []
        delegate: Shape {
            id: bird
            required property var modelData
            readonly property real direction: sky.flight && sky.flight.x1 < sky.flight.x0 ? -1 : 1
            readonly property real elapsed: sky.flight ? sky.seconds - sky.flight.at : 0
            readonly property real wingTip: 5.2 - 4.6 * Math.sin(elapsed * 2 * Math.PI * 2.05 + modelData.beat)
            width: 24
            height: 14
            scale: Math.max(0.38, sky.photoWidth * 0.012 * modelData.size / width)
            x: sky.flight ? sky.screenX(sky.mix(sky.flight.x0, sky.flight.x1, sky.flightProgress)
                                        - direction * modelData.behind) - width / 2 : 0
            y: sky.flight ? sky.screenY(sky.flight.y + modelData.down
                                       + 0.007 * Math.sin(elapsed * 1.6 + modelData.beat)) - height / 2 : 0
            opacity: sky.daylightOpacity * sky.fade(sky.flightProgress, 0.12) * 0.84
            ShapePath {
                fillColor: "#293248"
                strokeColor: "transparent"
                startX: 12; startY: 6.4
                PathCubic { x: 0.6; y: bird.wingTip; control1X: 8.5; control1Y: 4.0; control2X: 4; control2Y: bird.wingTip - 2 }
                PathCubic { x: 10.3; y: 8.2; control1X: 4.3; control1Y: bird.wingTip + 0.2; control2X: 6.8; control2Y: 7.0 }
                PathQuad { x: 12; y: 10.5; controlX: 11.2; controlY: 10.0 }
                PathQuad { x: 13.7; y: 8.2; controlX: 12.8; controlY: 10.0 }
                PathCubic { x: 23.4; y: bird.wingTip + 0.5; control1X: 17.2; control1Y: 7.0; control2X: 19.7; control2Y: bird.wingTip + 0.4 }
                PathCubic { x: 12; y: 6.4; control1X: 20; control1Y: bird.wingTip - 1.8; control2X: 15.5; control2Y: 4.3 }
            }
        }
    }

    Item {
        id: shootingStar
        readonly property real trail: sky.photoWidth * 0.061
        readonly property real thickness: Math.max(0.8, sky.photoWidth * 0.0006)
        visible: sky.meteor !== null
        width: 0
        height: 0
        x: sky.meteor ? sky.screenX(sky.mix(sky.meteor.x0, sky.meteor.x1, sky.meteorProgress)) : 0
        y: sky.meteor ? sky.screenY(sky.mix(sky.meteor.y0, sky.meteor.y1, sky.meteorProgress)) : 0
        rotation: sky.meteor ? Math.atan2(sky.screenY(sky.meteor.y1) - sky.screenY(sky.meteor.y0),
                                         sky.screenX(sky.meteor.x1) - sky.screenX(sky.meteor.x0)) * 180 / Math.PI : 0
        opacity: sky.nighttimeOpacity * sky.fade(sky.meteorProgress, 0.23) * 0.92

        Rectangle {
            width: shootingStar.trail
            height: shootingStar.thickness * 3.6
            x: -width
            y: -height / 2
            radius: height / 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#00b6b4fa" }
                GradientStop { position: 0.72; color: "#24c4bdf9" }
                GradientStop { position: 1; color: "#65e7deff" }
            }
        }
        Rectangle {
            width: shootingStar.trail * 0.94
            height: shootingStar.thickness
            x: -width
            y: -height / 2
            radius: height / 2
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#00e5dfff" }
                GradientStop { position: 0.65; color: "#b2ddd5ff" }
                GradientStop { position: 1; color: "#f7ffffff" }
            }
        }
        Rectangle {
            width: shootingStar.thickness * 2.7
            height: width
            x: -width / 2
            y: -height / 2
            radius: width / 2
            color: "#f9f5ff"
        }
    }
}
