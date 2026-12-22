import QtQuick
import org.kde.kirigami as Kirigami

Item {
    id: pulse
    implicitWidth: 19
    implicitHeight: 18
    readonly property int beat: 2 * Kirigami.Units.longDuration

    Row {
        anchors.centerIn: parent
        spacing: 2

        Repeater {
            model: ["#ad9bff", "#dac5ff", "#f3c5ec"]

            delegate: Item {
                id: note
                required property int index
                required property color modelData
                width: 4
                height: 14
                readonly property int delay: index * pulse.beat / 3
                readonly property bool moving: pulse.visible && pulse.beat > 2

                Rectangle {
                    id: bar
                    anchors.centerIn: parent
                    width: parent.width
                    height: 7
                    radius: width / 2
                    color: note.modelData
                    opacity: 0.8
                }

                SequentialAnimation {
                    running: note.moving
                    loops: Animation.Infinite
                    PauseAnimation { duration: note.delay }
                    ParallelAnimation {
                        NumberAnimation { target: bar; property: "height"; from: 7; to: 14; duration: pulse.beat; easing.type: Easing.InOutSine }
                        NumberAnimation { target: bar; property: "opacity"; from: 0.65; to: 1; duration: pulse.beat }
                    }
                    ParallelAnimation {
                        NumberAnimation { target: bar; property: "height"; from: 14; to: 7; duration: pulse.beat; easing.type: Easing.InOutSine }
                        NumberAnimation { target: bar; property: "opacity"; from: 1; to: 0.65; duration: pulse.beat }
                    }
                    PauseAnimation { duration: pulse.beat - note.delay }
                    onStopped: {
                        bar.height = 7;
                        bar.opacity = 0.8;
                    }
                }
            }
        }
    }
}
