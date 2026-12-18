// SPDX-License-Identifier: MIT
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQml.Models
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: dock
    preferredRepresentation: compactRepresentation
    Layout.minimumWidth: 0
    Layout.preferredWidth: 0
    Layout.maximumWidth: 0
    compactRepresentation: Item {}
    Item {
        id: bridge
        property var taskList: null
        property var tasks: []
        property int attempts: 0

        function isTask(item) {
            return !!item && item.isIcon === true && item.inPopup === false
                && item.tasksRoot !== undefined && typeof item.highlighted === "boolean";
        }

        function locateTask(root, depth) {
            if (isTask(root))
                return root;
            if (depth <= 0 || !root?.children)
                return null;
            for (const child of root.children) {
                const result = locateTask(child, depth - 1);
                if (result)
                    return result;
            }
            return null;
        }

        function locateIcon(item, depth) {
            if (/^Icon(?:_|\()/.test(String(item)) && item.source !== undefined)
                return item;
            if (depth > 0 && item?.children) {
                for (const child of item.children) {
                    const found = locateIcon(child, depth - 1);
                    if (found)
                        return found;
                }
            }
            return null;
        }

        function updateTasks() {
            tasks = taskList?.children?.filter(isTask) ?? [];
        }

        function discover() {
            let root = bridge;
            for (let depth = 0; root.parent && depth < 9; ++depth)
                root = root.parent;
            const sample = locateTask(root, 17);
            if (sample) {
                taskList = sample.parent;
                updateTasks();
                discovery.stop();
            } else if (++attempts >= 12) {
                discovery.stop();
            }
        }

        Component.onCompleted: discovery.start()
        Timer { id: discovery; interval: 400; repeat: true; onTriggered: bridge.discover() }
        Connections {
            target: bridge.taskList
            function onChildrenChanged() { Qt.callLater(bridge.updateTasks); }
        }
        Instantiator {
            model: bridge.tasks
            delegate: QtObject {
                id: motion
                required property var modelData
                property var icon: null
                property real baseScale: 1

                function animate() {
                    if (!icon) {
                        icon = bridge.locateIcon(modelData, 6);
                        if (!icon) return;
                        baseScale = icon.scale;
                    }
                    animation.stop();
                    animation.from = icon.scale;
                    animation.to = baseScale * (modelData.highlighted ? 1.13 : 1);
                    animation.start();
                }

                property NumberAnimation animation: NumberAnimation {
                    target: motion.icon
                    property: "scale"
                    duration: 145
                    easing.type: Easing.OutCubic
                }
                property Connections status: Connections {
                    target: motion.modelData
                    function onHighlightedChanged() { motion.animate(); }
                }
                Component.onDestruction: { if (icon) icon.scale = baseScale; }
            }
        }
    }
}
