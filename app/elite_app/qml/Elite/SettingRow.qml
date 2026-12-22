import QtQuick
import QtQuick.Templates as T
import "gvariant.js" as GV
import "css.js" as Css

// One setting: its name and what it does on the left, its control on the right.
// A setting that differs from Elite's default shows a dot and a reset arrow.
// When the text and the control don't fit side by side (narrow window, large text),
// the control moves under the text instead of anything being cut off.
Item {
    id: row
    property string moduleId
    property var spec                         // a row from the module data
    property bool last: false
    property bool highlighted: false          // search hit, flashes once
    property string query: ""
    property string context: ""               // search results: the group the setting lives in
    property string note: ""                  // long lists: where the row is ("3 of 207"), said by its control
    property bool noteAtEnd: false            // entered from below: a row with several stops says it on its last
    readonly property int rev: Store.revision
    readonly property var v: { rev; return Store.value(moduleId, spec.key) }
    readonly property bool changed: { rev; return Store.isChanged(moduleId, spec.key) }
    readonly property string kind: spec.kind
    readonly property real gap: Theme.s4
    readonly property real textMin: Math.min(260 * Theme.textScale, width * 0.45)
    // The control's own size, never the size it was stretched to (that would feed back into "stacked").
    readonly property real controlW: controlLoader.item ? controlLoader.item.implicitWidth : 0
    readonly property real controlH: controlLoader.item ? controlLoader.item.implicitHeight : 0
    // The reset arrow isn't counted (the text gives it room): a row must not change its shape, and move the
    // control under the pointer, because its value just changed.
    readonly property bool stacked: controlW + textMin + 2 * Theme.s4 + gap > width || kind === "strv"
    width: parent ? parent.width : 400
    implicitHeight: stacked
        ? textCol.implicitHeight + Theme.s2 + controlH + 2 * Theme.s3 + 4
        : Math.max(textCol.implicitHeight, controlH) + 2 * Theme.s3 + 4
    height: implicitHeight
    Accessible.role: Accessible.Grouping
    Accessible.name: spec.title
    // Pointed at or focused: the module's preview may show what this setting does.
    HoverHandler { id: rowHover }
    readonly property string pointKey: moduleId + ":" + spec.key
    readonly property bool pointed: rowHover.hovered || (!!controlLoader.item && controlLoader.item.activeFocus === true)
    onPointedChanged: {
        if (pointed) Store.setPointed(pointKey)
        else Store.clearPointed(pointKey)
    }
    Accessible.description: changed ? qsTr("Changed from Elite’s default") : ""

    function fmt(x) { return Store.fmt(spec, x) }
    // Writes the setting. A control that moved its own value (or a write that failed) is bound to
    // the stored value again, so it always shows what is really set. Returns "" or why not.
    function write(x, control, prop, read) {
        var err = Store.setValue(row.moduleId, row.spec.key, x)
        if (control) control[prop] = Qt.binding(read)
        return err
    }
    function defaultText() {
        var d = spec["default"]
        if (kind === "bool") return d ? qsTr("On") : qsTr("Off")
        if (kind === "choice") {
            for (var i = 0; i < spec.choices.length; i++) if (spec.choices[i][0] === d) return spec.choices[i][1]
        }
        if (kind === "strv" && Store.reordered(spec, v)) return Store.describeDefault(spec, v)
        if (kind === "strv") return d && d.length ? Store.plural(qsTr("%n item(s)", "", d.length), d.length) : qsTr("empty")
        return fmt(d)
    }

    Rectangle {
        id: flash
        anchors.fill: parent
        anchors.margins: 2
        radius: Theme.radiusControl
        color: Theme.selectionWash
        opacity: row.highlighted ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.slow } }
    }

    // Changed from the default: a dot in the accent, beside the name.
    Rectangle {
        visible: row.changed
        x: 6
        y: textCol.y + (Theme.lineHeight(Theme.bodySize) - 6) / 2
        width: 6
        height: 6
        radius: 3
        color: Theme.accentControl
    }

    Column {
        id: textCol
        x: Theme.s4
        y: row.stacked ? Theme.s3 + 2 : Math.round((row.height - height) / 2)
        width: row.stacked ? row.width - 2 * Theme.s4
                           : row.width - 2 * Theme.s4 - row.controlW - resetSlot.width - row.gap
        spacing: 2
        QuietLabel {
            width: parent.width
            visible: row.context !== ""
            text: row.context
            role: "caption"
            dim: true
        }
        QuietLabel {
            id: titleLabel
            width: parent.width
            text: row.spec.title
            // Pointed at, the setting's own key (as in dconf or a bug report). Made only while pointed at:
            // a page of 170 settings would otherwise carry 170 tooltips.
            HoverHandler { id: titleHover }
            Loader {
                active: titleHover.hovered && row.spec.key !== undefined
                sourceComponent: T.ToolTip {
                    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
                    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
                    id: keyTip
                    objectName: "settingKeyTip"
                    parent: titleLabel
                    visible: true
                    delay: 800
                    text: row.spec.key
                    y: -implicitHeight - 4
                    padding: 6
                    leftPadding: 10
                    rightPadding: 10
                    contentItem: Text {
                        text: keyTip.text
                        textFormat: Text.PlainText
                        font.family: Theme.monoFamily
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
        QuietLabel {
            width: parent.width
            visible: text !== ""
            text: row.spec.subtitle || ""
            role: "caption"
            dim: true
        }
        QuietLabel {
            width: parent.width
            visible: row.changed && row.kind !== "bool"
            text: qsTr("Elite default: %1").arg(row.defaultText())
            role: "caption"
            dim: true
        }
    }

    Item {
        id: resetSlot
        width: row.changed ? 32 : 0
        height: 32
        x: row.stacked ? row.width - Theme.s4 - width : controlLoader.x - width - Theme.s1
        y: row.stacked ? textCol.y - 4 : (row.height - height) / 2
        Loader {   // made only while the setting differs from Elite's default
            anchors.fill: parent
            active: row.changed
            sourceComponent: IconButton {
                iconName: "rotate-ccw"
                iconSize: 15
                text: qsTr("Reset %1 to Elite’s default (%2)").arg(row.spec.title).arg(row.defaultText())
                tip: qsTr("Back to Elite’s default: %1").arg(row.defaultText())
                onClicked: {
                    var before = row.v, mid = row.moduleId, k = row.spec.key, byKeys = visualFocus, had = activeFocus
                    if (Store.reset(mid, k)) return     // Store said why
                    Store.note(qsTr("Reset %1").arg(row.spec.title), function() { return Store.setValue(mid, k, before) })
                    if (had) Qt.callLater(row.focusControl, byKeys)
                }
            }
        }
    }

    Loader {
        id: controlLoader
        x: row.stacked ? Theme.s4 : row.width - Theme.s4 - row.controlW
        y: row.stacked ? textCol.y + textCol.height + Theme.s2 : Math.round((row.height - row.controlH) / 2)
        // Stretch only when stacked; otherwise the control keeps its own width.
        width: row.stacked && (row.kind === "double" || row.kind === "int" && row.intSlider() || row.kind === "strv")
               ? row.width - 2 * Theme.s4 : row.controlW
        height: row.controlH
        sourceComponent: {
            switch (row.spec.control) {      // a richer control the row asks for (presentation.json)
            case "pictures": return picturesC
            case "spot": return spotC
            case "presets": return presetsC
            }
            switch (row.kind) {
            case "bool": return boolC
            case "choice": return row.spec.choices.length <= 4 && row.choiceLength() <= 30 ? segC : dropC
            case "int": return row.intSlider() ? sliderC : stepC
            case "double": return sliderC
            case "color": return colorC
            case "string": return row.spec.items ? pickC : textC
            case "strv": return listC
            default: return variantC
            }
        }
    }
    // A slider for a range you judge by feel; a stepper for counts, positions and huge ranges.
    function intSlider() {
        var span = spec.max - spec.min
        if (span > 2000 || span <= 12) return false
        if (!spec.unit && !spec.percent && span <= 32) return false
        return true
    }
    function choiceLength() {
        var n = 0
        for (var i = 0; i < spec.choices.length; i++) n += spec.choices[i][1].length
        return n
    }

    Component {
        id: boolC
        Switch {
            id: sw
            objectName: "setting-" + row.spec.key
            checked: !!row.v
            accessibleName: row.spec.title
            listPlace: row.note
            onToggled: row.write(checked, sw, "checked", function() { return !!row.v })
        }
    }
    Component {
        id: segC
        Segmented {
            id: seg
            model: row.spec.choices
            current: row.v
            accessibleName: row.spec.title
            listPlace: row.note
            onActivated: function(value) { row.write(value, seg, "current", function() { return row.v }) }
        }
    }
    Component {
        id: dropC
        DropDown {
            id: dd
            choices: row.spec.choices
            current: row.v
            accessibleName: row.spec.title
            listPlace: row.note
            atEnd: !row.stacked
            onPicked: function(value) { row.write(value, dd, "current", function() { return row.v }) }
        }
    }
    Component {
        id: picturesC
        PictureChoice {
            id: pc
            objectName: "pictures-" + row.spec.key
            model: row.spec.choices
            pictures: row.spec.pictures
            current: row.v
            accessibleName: row.spec.title
            listPlace: row.note
            onActivated: function(value) { row.write(value, pc, "current", function() { return row.v }) }
        }
    }
    Component {
        id: spotC
        SpotPicker {
            id: sp
            objectName: "spot-" + row.spec.key
            model: row.spec.choices
            spots: row.spec.spots
            current: row.v
            accessibleName: row.spec.title
            listPlace: row.note
            onActivated: function(value) { row.write(value, sp, "current", function() { return row.v }) }
        }
    }
    Component {
        id: presetsC
        PresetChips {
            spec: row.spec
            value: row.v
            accessibleName: Store.named(row.spec.title, row.spec.unit, false)
            listPlace: row.note
            onPicked: function(x) { row.write(Math.round(x)) }
        }
    }
    Component {
        id: stepC
        Stepper {
            id: st
            // The stored value is always inside the range, even one set elsewhere beyond it, so the
            // stepper never shows a number other than the one in effect.
            readonly property real stored: Math.round(Number(row.v))
            from: Math.max(isFinite(stored) ? Math.min(row.spec.min, stored) : row.spec.min, -999999)
            to: Math.min(isFinite(stored) ? Math.max(row.spec.max, stored) : row.spec.max, 999999)
            value: Math.round(row.v)
            stepSize: Math.max(1, Math.round(row.spec.step || 1))
            defaultValue: row.spec["default"]
            unit: row.spec.unit || ""
            special: row.spec.special || null
            accessibleName: Store.named(row.spec.title, row.spec.unit, false)
            listPlace: row.note
            onValueModified: row.write(value, st, "value", function() { return Math.round(row.v) })
        }
    }
    Component {
        id: sliderC
        Slider {
            property bool isSlider: true
            implicitWidth: 300 * Math.min(1.2, Theme.textScale)
            from: row.spec.min
            to: row.spec.max
            stepSize: row.spec.step || (row.kind === "int" ? 1 : 0.01)
            value: Number(row.v)
            defaultValue: row.spec["default"]
            accessibleName: Store.named(row.spec.title, row.spec.unit, row.spec.percent)
            listPlace: row.note
            format: function(x) { return row.fmt(x) }
            // The slider binds its knob to the stored value again itself, once the drag ends.
            onMoved: function(x) { row.write(row.kind === "int" ? Math.round(x) : x) }
        }
    }
    Component {
        id: colorC
        ColorWell {
            id: cw
            value: row.v === undefined ? "" : String(row.v)
            // Stored as CSS (rgb(), rgba()): it has an opacity, and is written back as CSS.
            alpha: Css.isCss(row.spec["default"]) || Css.isCss(row.v)
            accessibleName: row.spec.title
            listPlace: row.note
            onPicked: function(c) { row.write(c, cw, "value", function() { return row.v }) }
        }
    }
    Component {
        id: textC
        T.TextField {
            id: tf
            implicitWidth: 220
            implicitHeight: Theme.controlHeight
            text: row.v === undefined ? "" : String(row.v)
            leftPadding: Theme.s3
            rightPadding: Theme.s3
            verticalAlignment: TextInput.AlignVCenter
            color: Theme.fg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.bodySize
            placeholderTextColor: Theme.fgDim
            Placeholder { hint: qsTr("Empty") }
            Accessible.name: row.spec.title
            // its description, on placeholderText (see Field.description)
            placeholderText: text === "" ? (row.note !== "" ? qsTr("Empty") + ". " + row.note : qsTr("Empty")) : row.note
            onEditingFinished: row.write(text, tf, "text", function() { return row.v === undefined ? "" : String(row.v) })
            background: Rectangle {
                radius: Theme.radiusControl
                color: Theme.card
                border.width: tf.activeFocus ? 2 : Theme.hairline
                border.color: tf.activeFocus ? Theme.focusRing : Theme.controlEdge
            }
        }
    }
    Component {   // an id (an app): picked by name from the ones installed, never typed
        id: pickC
        DropDown {
            id: pk
            readonly property var known: { row.rev; return Store.itemChoices(row.spec.items, []) }
            choices: {
                var c = known.map(function(k) { return [k, Store.itemInfo(row.spec.items, k).title] })
                if (row.v && known.indexOf(row.v) < 0)      // set to something not installed: say so
                    c.unshift([row.v, qsTr("%1 (not installed)").arg(row.fmt(row.v))])
                if (row.spec.noneLabel || !row.v) c.unshift(["", row.fmt("")])      // never an empty box
                return c
            }
            current: row.v
            accessibleName: row.spec.title
            listPlace: row.note
            atEnd: !row.stacked
            onPicked: function(value) { row.write(value, pk, "current", function() { return row.v }) }
        }
    }
    Component {
        id: listC
        ListEditor {
            id: le
            objectName: "list-" + row.spec.key
            shortcuts: !!row.spec.shortcut
            items: row.spec.items || ""
            ordered: !!row.spec.ordered
            addLabel: row.spec.addLabel ? row.spec.addLabel
                    : row.spec.shortcut ? qsTr("Add shortcut") : qsTr("Add to %1").arg(row.spec.title.toLowerCase())
            values: row.v || []
            accessibleName: row.spec.title
            listPlace: row.note
            placeAtEnd: row.noteAtEnd
            onChanged: function(vals) { row.write(vals, le, "values", function() { return row.v || [] }) }
        }
    }
    // Structured values (lists of shortcuts, colour overrides, numbers per animation): what the
    // value is, in words, and an Edit button named after its setting that opens the editor sheet.
    Component {
        id: variantC
        Row {
            spacing: Theme.s3
            readonly property string summary: { row.rev; return Store.structuredSummary(row.spec, row.v) }
            readonly property string colour: {
                if (row.spec.type !== "(bs)") return ""
                var x = GV.fromStore("(bs)", row.v)
                return x && x[0] ? Css.qt(x[1]) : ""
            }
            Rectangle {   // a colour override: its colour, over a light check so transparency shows
                visible: parent.colour !== ""
                width: 22; height: 22; radius: 6
                anchors.verticalCenter: parent.verticalCenter
                color: "#ffffff"
                Rectangle { x: 0; y: 0; width: 11; height: 11; color: "#c8ccd2"; topLeftRadius: 6 }
                Rectangle { x: 11; y: 11; width: 11; height: 11; color: "#c8ccd2"; bottomRightRadius: 6 }
                Rectangle { anchors.fill: parent; radius: 6; color: parent.parent.colour || "transparent"; border.width: Theme.hairline; border.color: Theme.edge }
            }
            QuietLabel {
                text: parent.summary
                dim: true
                width: Math.min(implicitWidth, 260 * Math.min(Theme.textScale, 1.25))
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
            }
            Button {
                id: editButton
                objectName: "edit-" + row.spec.key
                text: qsTr("Edit…")
                anchors.verticalCenter: parent.verticalCenter
                Accessible.name: qsTr("Edit %1").arg(row.spec.title)
                Accessible.description: row.note !== "" ? parent.summary + ". " + row.note : parent.summary
                onClicked: row.openEditor(editButton)
            }
        }
    }
    Component { id: editorC; ValueEditorSheet {} }
    Component { id: menuEditorC; MenuEditorSheet {} }
    function openEditor(from, demo) {
        var c = row.kind === "menu" ? menuEditorC : editorC
        var s = c.createObject(row, { moduleId: row.moduleId, spec: row.spec, origin: from, demo: demo || "" })
        s.closed.connect(function() { Qt.callLater(function() { s.destroy() }) })
        s.open()
        return s
    }
    // After a reset the arrow is gone: focus goes to the row's control, the first thing in it that
    // takes focus (a slider's handle, not the item around it), with its ring if the keys did it.
    function focusControl(byKeys) {
        var it = controlLoader.item
        if (!it) return
        var t = it.activeFocusOnTab ? it : it.nextItemInFocusChain(true)
        for (var p = t; p && p !== it; p = p.parent) {}
        if (!t || p !== it) t = it
        t.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
    }

    Rectangle {
        visible: !row.last
        anchors.bottom: parent.bottom
        x: Theme.s4
        width: parent.width - Theme.s4
        height: Theme.hairline
        color: Theme.divider
    }
}
