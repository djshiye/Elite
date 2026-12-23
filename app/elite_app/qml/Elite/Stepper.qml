import QtQuick
import QtQuick.Templates as T

// A whole number with − and +. Up and Down step it; the unit sits after the number.
T.SpinBox {
    id: control
    property string unit: ""
    property string accessibleName: ""
    property var defaultValue: undefined
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said after the rest
    editable: false
    implicitHeight: Theme.controlHeight
    implicitWidth: Math.ceil(Math.max(widest.advanceWidth, Theme.bodySize * 2)) + 2 * Theme.controlHeight + 2 * Theme.s3
    leftPadding: Theme.controlHeight
    rightPadding: Theme.controlHeight
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    // At its last value the step is still the stepper's: the key doesn't go on to scroll the page.
    Keys.priority: Keys.AfterItem
    Keys.onPressed: function(e) { if (e.key === Qt.Key_Up || e.key === Qt.Key_Down) e.accepted = true }
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    Accessible.role: Accessible.SpinBox
    Accessible.name: accessibleName
    // A screen reader reads the bare number: the value in words when they say more ("Automatic"),
    // and Elite's default when the value is not at it (Store.controlDescription, as sliders).
    readonly property string ownDescription: Store.controlDescription(textFromValue(value), value,
                                defaultValue !== undefined && defaultValue !== null ? textFromValue(Math.round(defaultValue)) : "")
    Accessible.description: listPlace === "" ? ownDescription : ownDescription === "" ? listPlace : ownDescription + ". " + listPlace
    // Qt's SpinBox makes its content item a Tab stop of its own: a silent stop with no role or
    // name right after the stepper. The stepper is one stop; its number is part of it.
    Component.onCompleted: contentItem.activeFocusOnTab = false
    property var special: null          // {"0": "Automatic"}: values shown as words
    textFromValue: function(v) {
        if (special && special[String(v)] !== undefined) return special[String(v)]
        return unit ? (unit === "%" ? v + "%" : v + " " + unit) : String(v)
    }
    // Sized for its widest text, so the buttons never move while stepping.
    readonly property string widestText: {
        var c = [textFromValue(from), textFromValue(to)]
        if (special) for (var k in special) c.push(special[k])
        var w = ""
        for (var i = 0; i < c.length; i++) if (c[i].length > w.length) w = c[i]
        return w
    }
    TextMetrics { id: widest; text: control.widestText; font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize; font.features: { "tnum": 1 } }

    contentItem: Text {
        id: valueText
        Accessible.ignored: true
        text: control.textFromValue(control.value)
        textFormat: Text.PlainText
        font.family: control.font.family
        font.pixelSize: control.font.pixelSize
        font.features: { "tnum": 1 }
        color: control.enabled ? Theme.fg : Theme.fgDisabled
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        width: Math.max(implicitWidth, Theme.bodySize * 3)
    }
    down.indicator: Rectangle {
        x: 0
        height: control.height
        width: Theme.controlHeight
        radius: Theme.radiusControl
        color: control.down.pressed ? Theme.pressed : (control.down.hovered ? Theme.hover : "transparent")
        Icon { anchors.centerIn: parent; name: "minus"; size: 14; color: control.value > control.from ? Theme.fg : Theme.fgDisabled }
    }
    up.indicator: Rectangle {
        x: control.width - width
        height: control.height
        width: Theme.controlHeight
        radius: Theme.radiusControl
        color: control.up.pressed ? Theme.pressed : (control.up.hovered ? Theme.hover : "transparent")
        Icon { anchors.centerIn: parent; name: "plus"; size: 14; color: control.value < control.to ? Theme.fg : Theme.fgDisabled }
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.card
        border.width: Theme.hairline
        border.color: Theme.controlEdge
        Rectangle { x: Theme.controlHeight; width: Theme.hairline; height: parent.height - 12; y: 6; color: Theme.divider }
        Rectangle { x: parent.width - Theme.controlHeight - Theme.hairline; width: Theme.hairline; height: parent.height - 12; y: 6; color: Theme.divider }
    }
    FocusRing { target: control; controlRadius: Theme.radiusControl }
}
