import QtQuick
import QtQuick.Templates as T

// On/off. The off trough is 3:1 against the card, so the state reads without colour;
// the knob springs and can be caught mid-flight.
T.Switch {
    id: control
    property string accessibleName: text
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said after the rest
    property bool busy: false
    property string showState: ""
    readonly property bool isHover: hovered || showState === "hover"
    readonly property bool isDown: down || showState === "pressed"
    implicitWidth: 44
    implicitHeight: 26
    padding: 0
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: accessibleName
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.description: listPlace

    indicator: Rectangle {
        id: track
        width: 44
        height: 26
        radius: height / 2
        anchors.verticalCenter: parent.verticalCenter
        color: control.checked ? Theme.accentTrack : Theme.trough
        opacity: control.enabled ? 1 : 0.45
        Behavior on color { ColorAnimation { duration: Theme.base } }
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: Theme.knob
            opacity: control.isHover && control.enabled ? 0.10 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.fast } }
        }
        Rectangle {
            id: knob
            objectName: "knob"
            width: control.isDown ? 26 : 22
            height: 22
            radius: 11
            y: 2
            x: control.checked ? track.width - width - 2 : 2
            color: Theme.knob
            border.width: Theme.dark ? 0 : 0.5
            border.color: Theme.knobEdge
            Behavior on x {
                enabled: !Theme.reduceMotion
                SpringAnimation { spring: Theme.springStiffness; damping: Theme.springDamping; epsilon: 0.25 }
            }
            Behavior on width { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
            Loader {   // made only while busy
                anchors.centerIn: parent
                active: control.busy
                sourceComponent: Spinner { size: 12; color: Theme.accentTrack }
            }
        }
        Rectangle {   // the knob's shadow, under it
            z: -1
            x: knob.x
            y: knob.y + 1
            width: knob.width
            height: knob.height
            radius: knob.radius
            color: Theme.knobShadow
            visible: !Theme.highContrast
        }
    }
    contentItem: Item {}
    FocusRing { target: control.indicator; shown: control.visualFocus || control.showState === "focus"; controlRadius: 13 }
}
