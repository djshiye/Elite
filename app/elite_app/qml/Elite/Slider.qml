import QtQuick
import QtQuick.Templates as T

// A slider with its value always shown, and a tick where Elite's default is,
// so you can see how far you have moved and get back by eye.
Item {
    id: root
    property real from: 0
    property real to: 1
    property real stepSize: 0.01
    property real value: 0
    property var defaultValue: undefined
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said after the rest
    property var format: function(v) { return String(v) }
    property alias pressed: slider.pressed
    property alias visualFocus: slider.visualFocus
    signal moved(real value)
    implicitWidth: valueLabel.width + Theme.s3 + 200
    implicitHeight: Theme.controlHeight
    // While dragging, where the knob is; otherwise what is stored, even a value set elsewhere
    // beyond the slider's ends (the knob then rests at that end, and the number says the truth).
    readonly property string valueText: format(slider.pressed ? slider.value : root.value)

    Label {
        id: valueLabel
        anchors.verticalCenter: parent.verticalCenter
        role: "body"
        tabular: true
        dim: true
        text: root.valueText
        width: Math.max(implicitWidth, Theme.bodySize * 3.4)
        horizontalAlignment: Text.AlignRight
        wrapMode: Text.NoWrap
        Accessible.ignored: true
    }

    T.Slider {
        id: slider
        x: valueLabel.width + Theme.s3
        width: root.width - x
        height: root.height
        from: root.from
        to: root.to
        stepSize: root.stepSize
        value: root.value
        snapMode: T.Slider.SnapAlways
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        onMoved: { root.moved(value); if (!pressed) rebind() }
        onPressedChanged: if (!pressed) rebind()
        // Once a move ends, the knob follows the stored value again, so a write that failed or a
        // change made elsewhere shows on it.
        function rebind() { value = Qt.binding(function() { return root.value }) }
        // Home and End go to the ends, Page Up and Page Down move a tenth of the range (at least a
        // step), as GTK's and ARIA's sliders do; the arrows still move one step. The new value is
        // written and said the same way an arrow's is (moved, then the accessible value changes).
        readonly property real pageStep: {
            var span = to - from, step = stepSize > 0 ? stepSize : span / 100
            return span <= 0 ? 0 : Math.max(step, Math.round(span / 10 / step) * step)
        }
        function moveTo(v) {
            var next = Math.min(to, Math.max(from, v))
            if (stepSize > 0) next = Math.min(to, Math.max(from, from + Math.round((next - from) / stepSize) * stepSize))
            if (next === value) return
            value = next
            moved()
        }
        Keys.onPressed: function(e) {
            if (e.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return
            if (e.key === Qt.Key_Home) moveTo(from)
            else if (e.key === Qt.Key_End) moveTo(to)
            else if (e.key === Qt.Key_PageUp) moveTo(value + pageStep)
            else if (e.key === Qt.Key_PageDown) moveTo(value - pageStep)
            else return
            e.accepted = true
        }
        Accessible.role: Accessible.Slider
        Accessible.name: root.accessibleName
        // The value in words when they say more than the number ("Automatic", "40%"), and
        // Elite's default when the value is not at it: Store.controlDescription, as steppers and fields.
        readonly property string ownDescription: Store.controlDescription(root.valueText, slider.value,
                                    root.defaultValue !== undefined ? root.format(root.defaultValue) : "")
        Accessible.description: root.listPlace === "" ? ownDescription : ownDescription === "" ? root.listPlace : ownDescription + ". " + root.listPlace

        background: Item {
            x: slider.leftPadding
            y: slider.topPadding + slider.availableHeight / 2 - 2
            width: slider.availableWidth
            height: 4
            Rectangle {   // trough
                anchors.fill: parent
                radius: 2
                color: Theme.trough
                opacity: slider.enabled ? 1 : 0.45
            }
            Rectangle {   // filled part
                width: slider.visualPosition * parent.width
                height: parent.height
                radius: 2
                color: slider.enabled ? Theme.accentTrack : Theme.fgDisabled
            }
            Rectangle {   // Elite's default
                id: mark
                visible: root.defaultValue !== undefined && root.to > root.from
                readonly property real pos: visible ? (Number(root.defaultValue) - root.from) / (root.to - root.from) : 0
                x: Math.round(pos * parent.width - 1)
                y: -4
                width: 2
                height: 12
                radius: 1
                color: Theme.fg
                opacity: 0.8
            }
        }
        handle: Rectangle {
            id: knob
            x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
            y: slider.topPadding + slider.availableHeight / 2 - height / 2
            width: 20
            height: 20
            radius: 10
            color: slider.enabled ? Theme.knob : Theme.knobDisabled
            border.width: Theme.hairline
            border.color: Theme.dark ? "transparent" : Theme.alpha(Theme.trough, 0.9)
            scale: slider.pressed && !Theme.reduceMotion ? 1.12 : 1
            Behavior on scale { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
            Rectangle {
                z: -1
                anchors.fill: parent
                anchors.topMargin: 1
                anchors.bottomMargin: -1
                radius: 10
                color: Theme.knobShadow
            }
            FocusRing { target: knob; shown: slider.visualFocus; controlRadius: 10 }
        }
    }

    // While dragging: the value above the knob.
    Rectangle {
        visible: slider.pressed
        x: slider.x + slider.handle.x + slider.handle.width / 2 - width / 2
        y: -height + 2
        width: bubbleText.implicitWidth + 16
        height: bubbleText.implicitHeight + 8
        radius: height / 2
        color: Theme.floating
        border.width: Theme.hairline
        border.color: Theme.glassEdge
        Text {
            id: bubbleText
            anchors.centerIn: parent
            text: root.valueText
            textFormat: Text.PlainText
            font.family: Theme.fontFamily
            font.pixelSize: Theme.captionSize
            font.weight: Theme.semibold
            font.features: { "tnum": 1 }
            color: Theme.fg
        }
    }
}
