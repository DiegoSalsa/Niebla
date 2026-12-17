// SPDX-License-Identifier: MIT
import QtQuick
import QtQuick.Layouts
import org.kde.ksysguard.sensors as Sensors

GridLayout {
    id: monitoring
    columns: 4
    uniformCellWidths: true
    columnSpacing: 8

    Sensors.Sensor { id: cpu; sensorId: "cpu/all/usage" }
    Sensors.Sensor { id: ram; sensorId: "memory/physical/usedPercent" }
    Sensors.Sensor { id: ramUsed; sensorId: "memory/physical/used" }
    Sensors.Sensor { id: ramTotal; sensorId: "memory/physical/total" }
    Sensors.Sensor { id: gpu; sensorId: "gpu/all/usage" }
    Sensors.Sensor { id: temperature; sensorId: "cpu/all/maximumTemperature" }

    function valueOf(sensor) {
        const raw = sensor.value;
        return sensor.status === Sensors.Sensor.Ready && typeof raw === "number" && Number.isFinite(raw)
               ? raw : NaN;
    }

    function gigabytes(bytes) {
        return (bytes / (1024 * 1024 * 1024)).toLocaleString(Qt.locale(), "f", 1);
    }

    HardwareMetric {
        Layout.fillWidth: true
        Layout.fillHeight: true
        name: qsTr("CPU")
        symbol: "cpu-symbolic"
        value: monitoring.valueOf(cpu)
        tint: "#c3a0f3"
    }
    HardwareMetric {
        Layout.fillWidth: true
        Layout.fillHeight: true
        name: qsTr("RAM")
        symbol: "memory-symbolic"
        value: monitoring.valueOf(ram)
        tint: "#a6bffd"
        detail: Number.isFinite(monitoring.valueOf(ramUsed)) && monitoring.valueOf(ramTotal) > 0
                ? qsTr("%1 / %2 GiB").arg(monitoring.gigabytes(monitoring.valueOf(ramUsed)))
                                      .arg(monitoring.gigabytes(monitoring.valueOf(ramTotal))) : ""
    }
    HardwareMetric {
        Layout.fillWidth: true
        Layout.fillHeight: true
        name: qsTr("GPU")
        symbol: "video-display-symbolic"
        value: monitoring.valueOf(gpu)
        tint: "#a9dbce"
    }
    HardwareMetric {
        Layout.fillWidth: true
        Layout.fillHeight: true
        name: qsTr("Temp. CPU")
        symbol: "temperature-symbolic"
        value: monitoring.valueOf(temperature) === 0 ? NaN : monitoring.valueOf(temperature)
        unit: qsTr("°C")
        tint: "#ebadab"
        detail: Number.isFinite(value) ? qsTr("Pico de núcleos") : ""
    }
}
