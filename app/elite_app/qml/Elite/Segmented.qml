import QtQuick
import QtQuick.Templates as T

// A few choices side by side. One Tab stop; Left and Right move the choice.
// The chosen segment sits on a raised thumb that slides (a spring, so it can be caught
// mid-flight); its label turns full strength and semibold while the others stay dim, so
// the choice reads without colour. High contrast adds an outline to the thumb.
T.Control {
    id: root
    property var model: []             // [[value, label], ...]
    property var current
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said once on the way in
    property bool _stepped: false           // Left or Right moved the choice: the place is not said again
    signal activated(var value)
    implicitHeight: Theme.controlHeight
    implicitWidth: row.implicitWidth + 8
    padding: 4
    hoverEnabled: true
    readonly property int currentIndex: {
        for (var i = 0; i < model.length; i++) if (model[i][0] === current) return i
        return -1
    }
    Accessible.role: Accessible.Grouping
    Accessible.name: accessibleName

    background: Rectangle {
        radius: Theme.radiusCard
        color: Theme.well
        border.width: Theme.highContrast ? 1 : 0
        border.color: Theme.edge
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
    Rectangle {   // the thumb, under the labels
        id: thumb
        // Read again as each segment is made: a row made in the background (long lists) makes its
        // segments after this first binds, and the Repeater's count doesn't change when they come.
        readonly property Item target: segs.made >= 0 && root.currentIndex >= 0 && segs.count > root.currentIndex
                                       ? segs.itemAt(root.currentIndex) : null
        // It appears where it belongs; only a later change (another choice) slides it.
        property bool placed: false
        visible: target !== null
        x: target ? target.x : 0
        width: target ? target.width : 0
        height: row.height
        radius: Theme.radiusControl
        color: Theme.thumb
        border.width: Theme.highContrast ? 1.5 : Theme.hairline
        border.color: Theme.thumbEdge
        Rectangle {   // a soft shadow under the thumb (light), a lit top edge (dark)
            z: -1
            anchors.fill: parent
            anchors.topMargin: 1
            anchors.bottomMargin: -1
            radius: parent.radius
            color: Theme.thumbShadow
        }
        Behavior on x {
            enabled: thumb.placed && !Theme.reduceMotion
            SpringAnimation { spring: Theme.springStiffness; damping: Theme.springDamping; epsilon: 0.25 }
        }
        Behavior on width {
            enabled: thumb.placed && !Theme.reduceMotion
            SpringAnimation { spring: Theme.springStiffness; damping: Theme.springDamping; epsilon: 0.25 }
        }
    }
    Row {
        id: row
        spacing: 0
        // Later, once the thumb has its first place, so it doesn't slide there. By then the control
        // may be gone (a page let go just after it was laid out), and so may `thumb`.
        onPositioningComplete: if (thumb.target && !thumb.placed) Qt.callLater(function() {
            if (thumb) thumb.placed = thumb.target !== null
        })
        Repeater {
            id: segs
            property int made: 0
            onItemAdded: made++
            onItemRemoved: made--
            model: root.model
            T.AbstractButton {
                id: seg
                required property var modelData
                required property int index
                readonly property bool sel: root.currentIndex === index
                checkable: true
                checked: sel
                text: modelData[1]
                height: root.availableHeight
                implicitWidth: Math.ceil(widest.advanceWidth) + 2 * Theme.s3
                TextMetrics { id: widest; text: seg.text; font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize; font.weight: Theme.semibold }
                focusPolicy: sel || activeFocus || root.currentIndex < 0 && index === 0 ? Qt.StrongFocus : Qt.NoFocus
                hoverEnabled: true
                Accessible.role: Accessible.RadioButton
                Accessible.name: text
                Accessible.checked: sel
                Accessible.description: sel && !root._stepped ? root.listPlace : ""
                onActiveFocusChanged: if (!activeFocus) Qt.callLater(root._left)
                onClicked: { root.current = modelData[0]; root.activated(modelData[0]) }
                Keys.onLeftPressed: root._step(-1)
                Keys.onRightPressed: root._step(1)
                background: Rectangle {
                    radius: Theme.radiusControl
                    color: !seg.sel && (seg.down || seg.showState === "pressed") ? Theme.pressed
                         : (!seg.sel && (seg.hovered || seg.showState === "hover") ? Theme.hover : "transparent")
                    Behavior on color { ColorAnimation { duration: Theme.fast } }
                }
                property string showState: ""
                contentItem: Text {
                    id: segLabel
                    text: seg.text
                    textFormat: Text.PlainText
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.bodySize
                    font.weight: seg.sel ? Theme.semibold : Theme.regular
                    color: !root.enabled ? Theme.fgDisabled : (seg.sel ? Theme.fg : Theme.fgDim)
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                FocusRing { target: seg; controlRadius: Theme.radiusControl }
            }
        }
    }
    }
    function _left() {
        for (var i = 0; i < segs.count; i++) if (segs.itemAt(i) && segs.itemAt(i).activeFocus) return
        _stepped = false
    }
    function _step(d) {
        _stepped = true
        var i = Math.max(0, Math.min(model.length - 1, currentIndex + d))
        if (i === currentIndex) return
        current = model[i][0]
        activated(current)
        segs.itemAt(i).forceActiveFocus(Qt.TabFocusReason)
    }
}
