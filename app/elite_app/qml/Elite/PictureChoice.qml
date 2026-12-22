import QtQuick
import QtQuick.Templates as T

// A few choices as small pictures, each with its name under it: where the panel sits, how the
// menu is laid out, how icons are drawn. It works like Segmented: one Tab stop, Left and Right
// (or Up and Down) move the choice, and a screen reader hears radio buttons with their names.
// The chosen card has an accent outline and a check, and its picture's subject turns the accent.
T.Control {
    id: root
    property var model: []             // [[value, label], ...]
    property var pictures: ({})        // {String(value): sketch name}; a value without one shows its name only
    property var current
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said once on the way in
    property bool _stepped: false
    signal activated(var value)
    readonly property real cardW: Math.round(92 * Math.max(1, Theme.textScale * 0.9))
    readonly property real sketchW: cardW - 2 * Theme.s2
    implicitWidth: row.implicitWidth
    implicitHeight: row.implicitHeight
    hoverEnabled: true
    readonly property int currentIndex: {
        for (var i = 0; i < model.length; i++) if (model[i][0] === current) return i
        return -1
    }
    Accessible.role: Accessible.Grouping
    Accessible.name: accessibleName

    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            spacing: Theme.s2
            Repeater {
                id: cards
                model: root.model
                T.AbstractButton {
                    id: card
                    required property var modelData
                    required property int index
                    readonly property bool sel: root.currentIndex === index
                    checkable: true
                    checked: sel
                    text: modelData[1]
                    objectName: "picture-" + String(modelData[0])
                    width: root.cardW
                    implicitHeight: Theme.s2 + sketch.height + Theme.s1 + label.height + Theme.s2
                    // Every card as tall as the tallest, so a name on two lines doesn't make one stick out.
                    height: Math.max(implicitHeight, root._tallest)
                    onImplicitHeightChanged: root._measure()
                    Component.onCompleted: root._measure()
                    focusPolicy: sel || activeFocus || root.currentIndex < 0 && index === 0 ? Qt.StrongFocus : Qt.NoFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: text
                    Accessible.checked: sel
                    Accessible.description: sel && !root._stepped ? root.listPlace : ""
                    onActiveFocusChanged: if (!activeFocus) Qt.callLater(root._left)
                    onClicked: root._choose(index, false)
                    Keys.onLeftPressed: root._step(-1)
                    Keys.onRightPressed: root._step(1)
                    Keys.onUpPressed: root._step(-1)
                    Keys.onDownPressed: root._step(1)
                    background: Rectangle {
                        radius: Theme.radiusCard
                        color: card.down ? Theme.pressed : card.hovered && !card.sel ? Theme.hover : Theme.well
                        border.width: card.sel ? 2 : Theme.hairline
                        border.color: card.sel ? Theme.accentControl : Theme.edge
                        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
                        Behavior on color { ColorAnimation { duration: Theme.fast } }
                    }
                    contentItem: Item {
                        Sketch {
                            id: sketch
                            x: Theme.s2
                            y: Theme.s2
                            width: root.sketchW
                            height: Math.round(width * 52 / 80)
                            name: root.pictures[String(card.modelData[0])] || ""
                            chosen: card.sel
                            opacity: root.enabled ? 1 : 0.5
                        }
                        Text {
                            id: label
                            x: Theme.s1
                            y: sketch.y + sketch.height + Theme.s1
                            width: card.width - 2 * Theme.s1
                            text: card.text
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.captionSize
                            font.weight: card.sel ? Theme.semibold : Theme.regular
                            color: !root.enabled ? Theme.fgDisabled : (card.sel ? Theme.fg : Theme.fgDim)
                        }
                        Rectangle {    // the check on the chosen card, so it reads without colour
                            visible: card.sel
                            x: card.width - width - 5
                            y: 5
                            width: 16
                            height: 16
                            radius: 8
                            color: Theme.accentControl
                            Icon {
                                anchors.centerIn: parent
                                name: "check"
                                size: 11
                                color: Theme.onAccent
                            }
                        }
                    }
                    FocusRing { target: card; controlRadius: Theme.radiusCard }
                }
            }
        }
    }
    property real _tallest: 0
    function _measure() {
        var h = 0
        for (var i = 0; i < cards.count; i++) { var c = cards.itemAt(i); if (c) h = Math.max(h, c.implicitHeight) }
        _tallest = h
    }
    function _left() {
        for (var i = 0; i < cards.count; i++) if (cards.itemAt(i) && cards.itemAt(i).activeFocus) return
        _stepped = false
    }
    function _step(d) {
        _stepped = true
        var i = Math.max(0, Math.min(model.length - 1, currentIndex + d))
        if (i !== currentIndex) _choose(i, true)
    }
    // The choice is written first, then focus moves: a screen reader asks about the newly focused card
    // at once, so the work a write sets off (previews redrawn) must be done by then, or it waits for it.
    // A focused card stays a Tab stop until focus leaves it (Qt refuses to take it out while focused).
    function _choose(i, byKeys) {
        var had = byKeys
        for (var j = 0; j < cards.count; j++) if (cards.itemAt(j) && cards.itemAt(j).activeFocus) had = true
        if (i !== currentIndex) {
            current = model[i][0]
            activated(current)
        }
        if (had && cards.itemAt(i)) cards.itemAt(i).forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.MouseFocusReason)
    }
}
