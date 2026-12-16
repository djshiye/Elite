// SPDX-License-Identifier: Apache-2.0
// A vertical volume fader with a live level meter beside it.
import QtQuick

Item {
    id: fader

    required property QtObject theme
    property real value: 0          // 0 – maximum
    property real maximum: 1
    property real peak: 0           // 0 – 1
    property bool meterVisible: false
    property bool muted: false
    readonly property bool pressed: mouse.pressed

    /** The user moved the fader. */
    signal moved(real value)
    /** The user asked for the default level (double-click). */
    signal resetRequested()

    implicitWidth: 56
    implicitHeight: 220

    readonly property real _travel: track.height - handle.height
    readonly property real _fraction: maximum > 0 ? Math.min(Math.max(value / maximum, 0), 1) : 0

    function _valueAt(y) {
        const fraction = 1 - (y - handle.height / 2 - track.y) / _travel;
        return Math.min(Math.max(fraction, 0), 1) * maximum;
    }

    // Groove
    Rectangle {
        id: track
        width: 8
        radius: 4
        color: fader.theme.track
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        x: fader.meterVisible ? (fader.width - width - 14) / 2 : (fader.width - width) / 2
        Behavior on x { NumberAnimation { duration: fader.theme.smooth; easing.type: Easing.OutCubic } }

        // Filled part
        Rectangle {
            width: parent.width
            radius: parent.radius
            anchors.bottom: parent.bottom
            height: handle.height / 2 + fader._fraction * fader._travel
            color: fader.muted ? fader.theme.mutedFill
                 : fader.value > 1.001 ? fader.theme.danger : fader.theme.accent
            Behavior on color { ColorAnimation { duration: fader.theme.quick } }
        }

        // 100 % mark, shown when the fader can go above it.
        Rectangle {
            visible: fader.maximum > 1.001
            width: 18
            height: 2
            radius: 1
            color: fader.theme.dim
            anchors.horizontalCenter: parent.horizontalCenter
            y: handle.height / 2 + (1 - 1 / fader.maximum) * fader._travel - 1
            z: -1
        }
    }

    // Level meter
    Rectangle {
        id: meter
        width: 5
        radius: 2.5
        color: fader.theme.track
        anchors.top: track.top
        anchors.bottom: track.bottom
        anchors.left: track.right
        anchors.leftMargin: 9
        opacity: fader.meterVisible ? 1 : 0
        visible: opacity > 0
        clip: true
        Behavior on opacity { NumberAnimation { duration: fader.theme.smooth } }

        // The colour scale is fixed to the meter's height (green, then amber,
        // red only near the top); the level just reveals more of it.
        Item {
            id: meterFill
            width: parent.width
            anchors.bottom: parent.bottom
            clip: true
            property real shown: 0
            height: parent.height * shown

            Rectangle {
                width: parent.width
                height: meter.height
                radius: meter.radius
                anchors.bottom: parent.bottom
                gradient: Gradient {
                    GradientStop { position: 0.0; color: fader.theme.meterHigh }
                    GradientStop { position: 0.12; color: fader.theme.meterMid }
                    GradientStop { position: 0.4; color: fader.theme.meterLow }
                    GradientStop { position: 1.0; color: fader.theme.meterLow }
                }
            }

            // Fast attack, slow release: how real meters read.
            readonly property real target: fader.muted ? 0 : Math.min(Math.max(fader.peak, 0), 1)
            onTargetChanged: {
                if (target >= shown) {
                    release.stop();
                    shown = target;
                } else {
                    release.to = target;
                    release.restart();
                }
            }
            NumberAnimation { id: release; target: meterFill; property: "shown"; duration: 220; easing.type: Easing.OutQuad }
        }
    }

    // Handle
    Rectangle {
        id: handle
        width: 30
        height: 18
        radius: 9
        color: fader.theme.handle
        border.color: "#30000000"
        border.width: 1
        anchors.horizontalCenter: track.horizontalCenter
        y: track.y + (1 - fader._fraction) * fader._travel
        scale: mouse.pressed ? 1.12 : mouse.containsMouse ? 1.05 : 1
        Behavior on scale { NumberAnimation { duration: fader.theme.quick; easing.type: Easing.OutBack } }

        Rectangle { // grip line
            width: 12; height: 2; radius: 1
            anchors.centerIn: parent
            color: fader.muted ? fader.theme.mutedFill : fader.theme.accent
        }
        // Soft shadow
        Rectangle {
            z: -1
            anchors.fill: parent
            anchors.topMargin: 2
            anchors.bottomMargin: -2
            radius: parent.radius
            color: "#28000000"
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.PointingHandCursor
        property real grabOffset: 0

        onPressed: event => {
            // Grabbing the handle keeps it under the finger; clicking the
            // groove jumps there.
            const centre = handle.y + handle.height / 2;
            grabOffset = Math.abs(event.y - centre) <= handle.height ? event.y - centre : 0;
            fader.moved(fader._valueAt(event.y - grabOffset));
        }
        onPositionChanged: event => {
            if (pressed)
                fader.moved(fader._valueAt(event.y - grabOffset));
        }
        onDoubleClicked: fader.resetRequested()
        onWheel: wheel => {
            const steps = wheel.angleDelta.y / 120;
            if (steps !== 0)
                fader.moved(Math.min(Math.max(fader.value + steps * 0.02, 0), fader.maximum));
        }
    }
}
