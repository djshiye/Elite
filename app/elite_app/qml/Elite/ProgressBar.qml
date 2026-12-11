import QtQuick
import QtQuick.Templates as T

T.ProgressBar {
    id: control
    implicitWidth: 240
    implicitHeight: 6
    Accessible.role: Accessible.ProgressBar
    background: Rectangle { radius: 3; color: Theme.alpha(Theme.trough, 0.45) }
    contentItem: Item {
        Rectangle {
            width: control.indeterminate ? parent.width * 0.3 : parent.width * control.visualPosition
            height: parent.height
            radius: 3
            color: Theme.accentTrack
            Behavior on width { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
            SequentialAnimation on x {
                running: control.indeterminate && control.visible && !Theme.reduceMotion   // never on a hidden page
                loops: Animation.Infinite
                NumberAnimation { from: 0; to: control.width * 0.7; duration: 900; easing.type: Easing.InOutCubic }
                NumberAnimation { from: control.width * 0.7; to: 0; duration: 900; easing.type: Easing.InOutCubic }
            }
        }
    }
}
