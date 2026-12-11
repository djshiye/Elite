import QtQuick

// A busy indicator in the form people already know: short spokes that fade around a circle and
// step round clockwise, brightest spoke first. Unlike a turning arc it still reads as "working"
// in a still frame or a screenshot. With reduced motion it stops stepping and pulses gently.
Item {
    id: sp
    property real size: 16
    property color color: Theme.fgDim
    property bool running: true
    readonly property int spokes: 8
    width: size
    height: size
    Accessible.role: Accessible.Animation
    Accessible.name: qsTr("Working")

    property int step: 0
    NumberAnimation on step {   // an int, so the turn moves in whole spokes like the platform's
        running: sp.running && sp.visible && !Theme.reduceMotion
        from: 0; to: sp.spokes; duration: 800; loops: Animation.Infinite
    }

    Item {
        anchors.fill: parent
        rotation: sp.step * 360 / sp.spokes
        Repeater {
            model: sp.spokes
            Rectangle {
                required property int index
                width: Math.max(1.5, sp.size * 0.11)
                height: sp.size * 0.3
                radius: width / 2
                antialiasing: true
                color: sp.color
                opacity: 1 - index * 0.8 / sp.spokes
                x: (sp.size - width) / 2
                y: 0
                transform: Rotation {
                    origin.x: width / 2
                    origin.y: sp.size / 2
                    angle: -index * 360 / sp.spokes
                }
            }
        }
    }

    SequentialAnimation on opacity {
        running: sp.running && sp.visible && Theme.reduceMotion
        loops: Animation.Infinite
        NumberAnimation { to: 0.4; duration: 600; easing.type: Easing.InOutSine }
        NumberAnimation { to: 1; duration: 600; easing.type: Easing.InOutSine }
    }
}
