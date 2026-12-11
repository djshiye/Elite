import QtQuick

// The keyboard focus ring: 2 px in the accent, 2 px outside the control, concentric with it.
Rectangle {
    id: ring
    property Item target: parent
    property real controlRadius: Theme.radiusControl
    property bool shown: !!target && (target.visualFocus === true || target.showState === "focus")
    anchors.fill: target
    anchors.margins: -4
    radius: controlRadius + 4
    color: "transparent"
    border.width: 2
    border.color: Theme.focusRing
    visible: shown
    z: 100
}
