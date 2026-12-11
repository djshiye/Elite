import QtQuick
import QtQuick.Templates as T

// An overlay scroll bar: a slim thumb that shows while scrolling or when the pointer is near,
// and widens under the pointer. It never takes space from the content.
T.ScrollBar {
    id: control
    implicitWidth: 14
    padding: 3
    minimumSize: 0.08
    hoverEnabled: true
    visible: size < 1
    Accessible.role: Accessible.ScrollBar
    contentItem: Rectangle {
        implicitWidth: control.hovered || control.pressed ? 8 : 6
        radius: width / 2
        x: control.width - width - 3
        color: Theme.fg
        opacity: control.pressed ? 0.45 : (control.hovered ? 0.34 : (control.active ? 0.26 : 0))
        Behavior on opacity { NumberAnimation { duration: control.active ? Theme.fast : 600 } }
        Behavior on implicitWidth { NumberAnimation { duration: Theme.fast } }
    }
}
