import QtQuick
import QtQuick.Templates as T

// "Where does it show up?" picked on a small screen: each place a pop-up can go is a spot you click,
// the chosen one filled in the accent. Choices that aren't a place ("Automatic") sit beside the screen.
// One Tab stop. Left and Right go through the choices in reading order; Up and Down move between
// rows of spots. A screen reader hears radio buttons named as the setting's own choices.
T.Control {
    id: root
    property var model: []             // [[value, label], ...]
    property var spots: ({})           // {String(value): [column, row]} on a 3 x 3 grid
    property var current
    property string accessibleName: ""
    property string listPlace: ""
    property bool _stepped: false
    signal activated(var value)
    readonly property real screenW: Math.round(156 * Math.max(1, Theme.textScale * 0.9))
    readonly property real screenH: Math.round(screenW * 0.6)
    // Spots first, top row to bottom, left to right; then the choices that aren't a place.
    readonly property var ordered: {
        var placed = [], other = []
        for (var i = 0; i < model.length; i++) {
            var s = spots[String(model[i][0])]
            if (s) placed.push({ value: model[i][0], label: model[i][1], col: s[0], row: s[1] })
            else other.push({ value: model[i][0], label: model[i][1], col: -1, row: -1 })
        }
        placed.sort(function(a, b) { return a.row - b.row || a.col - b.col })
        return placed.concat(other)
    }
    readonly property int currentIndex: {
        for (var i = 0; i < ordered.length; i++) if (ordered[i].value === current) return i
        return -1
    }
    readonly property bool hasOthers: ordered.length > 0 && ordered[ordered.length - 1].col < 0
    implicitWidth: screen.width + (hasOthers ? Theme.s3 + others.implicitWidth : 0)
    implicitHeight: Math.max(screen.height, others.implicitHeight)
    hoverEnabled: true
    Accessible.role: Accessible.Grouping
    Accessible.name: accessibleName

    component Choice: T.AbstractButton {
        id: ch
        property Item picker
        property var modelData
        property int index
        readonly property bool sel: picker.currentIndex === index
        checkable: true
        checked: sel
        text: modelData.label
        objectName: "spot-" + String(modelData.value)
        hoverEnabled: true
        focusPolicy: sel || activeFocus || picker.currentIndex < 0 && index === 0 ? Qt.StrongFocus : Qt.NoFocus
        Accessible.role: Accessible.RadioButton
        Accessible.name: text
        Accessible.checked: sel
        Accessible.description: sel && !picker._stepped ? picker.listPlace : ""
        onActiveFocusChanged: if (!activeFocus) Qt.callLater(picker._left)
        onClicked: picker._pick(index, false)
        Keys.onLeftPressed: picker._pick(index - 1, true)
        Keys.onRightPressed: picker._pick(index + 1, true)
        Keys.onUpPressed: picker._pick(picker._vertical(index, -1), true)
        Keys.onDownPressed: picker._pick(picker._vertical(index, 1), true)
    }

    contentItem: Item {
        implicitWidth: root.implicitWidth
        implicitHeight: root.implicitHeight
        Rectangle {
            id: screen
            width: root.screenW
            height: root.screenH
            radius: Theme.radiusControl + 2
            color: Theme.well
            border.width: Theme.hairline
            border.color: Theme.edge
            Rectangle {     // the top bar, so "top" reads at a glance
                x: 1; y: 1
                width: parent.width - 2
                height: Math.round(parent.height * 0.08)
                topLeftRadius: parent.radius - 1
                topRightRadius: parent.radius - 1
                color: Theme.dark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.08)
            }
            Repeater {
                id: spotRep
                model: root.ordered.length
                Loader {
                    id: spotLd
                    required property int index
                    active: root.ordered[index].col >= 0
                    sourceComponent: Choice {
                        id: spot
                        picker: root
                        modelData: root.ordered[spotLd.index]
                        index: spotLd.index
                        readonly property real pad: Math.round(screen.width * 0.06)
                        readonly property real barH: Math.round(screen.height * 0.08)
                        width: Math.round(screen.width * 0.26)
                        height: Math.round(screen.height * 0.2)
                        x: [pad, (screen.width - width) / 2, screen.width - width - pad][modelData.col]
                        y: [barH + pad * 0.6, (screen.height - height) / 2 + barH / 2, screen.height - height - pad * 0.8][modelData.row]
                        background: Rectangle {
                            radius: height / 2.6
                            color: spot.sel ? Theme.accentControl
                                 : spot.down ? Theme.pressed : spot.hovered ? Theme.hover : "transparent"
                            border.width: spot.sel ? 0 : 1.5
                            border.color: spot.hovered ? Theme.fgDim : Theme.controlEdge
                            Behavior on color { ColorAnimation { duration: Theme.fast } }
                        }
                        contentItem: Item {}
                        FocusRing { target: spot; controlRadius: spot.height / 2.6 }
                        // Pointed at: the place's name, as the setting's own choices say it.
                        Loader {
                            active: spot.hovered
                            sourceComponent: T.ToolTip {
                                id: spotTip
                                parent: spot
                                visible: true
                                delay: 300
                                text: spot.text
                                implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
                                implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
                                x: (spot.width - implicitWidth) / 2
                                y: -implicitHeight - 6
                                padding: 6
                                leftPadding: 10
                                rightPadding: 10
                                contentItem: Text {
                                    text: spotTip.text
                                    textFormat: Text.PlainText
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.captionSize
                                    color: Theme.fg
                                }
                                background: Rectangle {
                                    radius: Theme.radiusControl
                                    color: Theme.floating
                                    border.width: Theme.hairline
                                    border.color: Theme.glassEdge
                                }
                            }
                        }
                    }
                }
            }
        }
        Column {
            id: others
            x: screen.width + Theme.s3
            y: (screen.height - height) / 2
            spacing: Theme.s1
            visible: root.hasOthers
            Repeater {
                id: otherRep
                model: root.ordered.length
                Loader {
                    id: otherLd
                    required property int index
                    active: root.ordered[index].col < 0
                    sourceComponent: Choice {
                        id: chip
                        picker: root
                        modelData: root.ordered[otherLd.index]
                        index: otherLd.index
                        implicitHeight: Theme.controlHeight
                        implicitWidth: chipText.implicitWidth + 2 * Theme.s3 + 20
                        background: Rectangle {
                            radius: Theme.radiusControl
                            color: chip.down ? Theme.pressed : chip.hovered ? Theme.hover : Theme.well
                            border.width: Theme.hairline
                            border.color: Theme.edge
                        }
                        contentItem: Item {
                            Rectangle {    // a radio dot, so the choice reads without colour
                                x: Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                width: 12; height: 12; radius: 6
                                color: "transparent"
                                border.width: chip.sel ? 4 : 1.5
                                border.color: chip.sel ? Theme.accentControl : Theme.fgDim
                            }
                            Text {
                                id: chipText
                                x: Theme.s2 + 18
                                anchors.verticalCenter: parent.verticalCenter
                                text: chip.text
                                textFormat: Text.PlainText
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.bodySize
                                font.weight: chip.sel ? Theme.semibold : Theme.regular
                                color: root.enabled ? Theme.fg : Theme.fgDisabled
                            }
                        }
                        FocusRing { target: chip; controlRadius: Theme.radiusControl }
                    }
                }
            }
        }
    }
    // The chosen spot's name under the screen would repeat the row; the screen says it by its spot.

    function _item(i) {
        var l = root.ordered[i].col >= 0 ? spotRep.itemAt(i) : otherRep.itemAt(i)
        return l ? l.item : null
    }
    function _vertical(i, d) {
        var o = ordered[i]
        if (o.col < 0) {      // a choice beside the screen: Down goes to the first spot, Up to the last
            var spotsN = 0
            for (var k = 0; k < ordered.length; k++) if (ordered[k].col >= 0) spotsN++
            return spotsN === 0 ? i : (d > 0 ? 0 : spotsN - 1)
        }
        var best = -1, bestCost = 1e9
        for (var j = 0; j < ordered.length; j++) {
            var p = ordered[j]
            if (p.col < 0 || (p.row - o.row) * d <= 0) continue
            var cost = Math.abs(p.row - o.row) * 10 + Math.abs(p.col - o.col)
            if (cost < bestCost) { bestCost = cost; best = j }
        }
        return best < 0 ? i : best
    }
    function _left() {
        for (var i = 0; i < ordered.length; i++) { var it = _item(i); if (it && it.activeFocus) return }
        _stepped = false
    }
    // The choice is written first, then focus moves (as PictureChoice); a focused spot stays a Tab stop
    // until focus leaves it. Right from the last choice and Left from the first wrap around, so no
    // key is a dead end (Automatic sits after the nine spots).
    function _pick(i, byKey) {
        if (byKey) _stepped = true
        if (ordered.length === 0) return
        i = (i + ordered.length) % ordered.length
        var had = byKey
        for (var j = 0; j < ordered.length; j++) { var f = _item(j); if (f && f.activeFocus) had = true }
        if (i !== currentIndex) {
            current = ordered[i].value
            activated(current)
        }
        var it = _item(i)
        if (had && it) it.forceActiveFocus(byKey ? Qt.TabFocusReason : Qt.MouseFocusReason)
    }
}
