import QtQuick
import org.kde.kwin

SceneEffect {
    delegate: Item {}
    DBusCall {
        id: desktop
        service: "org.kde.kglobalaccel"
        path: "/component/kwin"
        dbusInterface: "org.kde.kglobalaccel.Component"
        method: "invokeShortcut"
        arguments: ["Show Desktop"]
    }
    PinchGestureHandler {
        direction: PinchGestureHandler.Direction.Contracting
        fingerCount: 3
        onActivated: desktop.call()
    }
}
