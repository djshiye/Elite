import QtQuick
import QtQuick.Templates as T
import "gvariant.js" as GV
import "css.js" as Css
import "spawnitems.js" as SI

// The editor for a structured setting: Spawn's shortcut lists, power buttons, colour overrides and
// presets, and Dash to Panel's per-animation numbers. Each type gets a form that says what the
// value means. Every type can also be edited as text, in GLib's own notation, checked as you
// type, as today's app does. Nothing is written until Save. Values come from Store as plain JSON
// (a dict is an object) and go back through Store.setValue; a type with no plain form goes as
// GLib text through Store.variantText and Store.setVariantText. Either returns "" or a sentence,
// which the sheet shows in place. Focus starts on the first field and goes back to the Edit
// button when the sheet closes.
Sheet {
    id: ed
    property string moduleId
    property var spec: ({})
    property Item origin: null
    property string demo: ""                     // renders: "text", "invalid", "field-error" or "save-error"
    readonly property string type: spec.type || ""
    readonly property string key: spec.key || ""
    readonly property bool plain: GV.hasPlainForm(type)
    readonly property var start: plain ? GV.fromPlain(type, Store.value(moduleId, key)) : GV.read(type, Store.variantText(moduleId, key))
    readonly property var dflt: GV.fromStore(type, spec["default"])
    property string saveError: ""                // the bridge's sentence when it refuses the value
    readonly property string form: formFor(type, key)
    readonly property var extra: SI.FIELDS[key] || ({})
    property bool asText: form === ""
    property var work: start
    property string draft: ""
    property var bad: ({})                       // form fields that don't hold a valid value
    readonly property int badCount: { var n = 0; for (var k in bad) if (bad[k]) n++; return n }
    readonly property var check: asText ? GV.parse(type, draft) : ({ ok: badCount === 0, value: work })
    readonly property string result: check.ok && check.value !== null ? GV.print(type, check.value) : ""
    readonly property bool changed: check.ok && start !== null && !GV.same(type, check.value, start)
    readonly property bool atDefault: check.ok && dflt !== null && GV.same(type, check.value, dflt)
    title: spec.title || ""
    subtitle: spec.subtitle || ""
    maxWidth: 580
    autoFocus: false
    returnFocus: origin

    function formFor(t, k) {
        if (/^a\{s[ynqiuxtd]\}$/.test(t)) return "numbers"
        if (t === "(bi)") return "override-number"
        if (t === "(bs)") return "override-colour"
        if (t === "aa{ss}") return "entries"
        if (t === "a(ib)") return "toggles"
        if (t === "aas" && k === "menu-themes") return "presets"
        return ""
    }
    function setBad(name, isBad) { var b = Object.assign({}, bad); b[name] = isBad; bad = b }
    function showText(on) {
        if (on === asText) return
        if (on) {
            draft = GV.pretty(type, work)
            asText = true
            Qt.callLater(function() { textArea.forceActiveFocus(Qt.OtherFocusReason) })
        } else {
            var r = GV.parse(type, draft)
            if (!r.ok) return
            work = r.value
            bad = ({})
            asText = false
            Qt.callLater(focusFirst)
        }
    }
    function useDefault() {
        work = dflt
        bad = ({})
        if (asText) draft = GV.pretty(type, dflt)
        voice.say(qsTr("Elite’s default is filled in. Save to keep it."))
        Qt.callLater(focusFirst)          // "Use default" turns itself off: focus goes to the first field
    }
    function save() {
        if (!check.ok || !changed) return
        var mid = moduleId, k = key, t = spec.title
        var err, undo
        if (plain) {
            var before = Store.value(mid, k)
            err = Store.setValue(mid, k, atDefault ? spec["default"] : GV.toPlain(type, check.value))
            undo = function() { return Store.setValue(mid, k, before) }
        } else {
            var beforeText = Store.variantText(mid, k)
            err = Store.setVariantText(mid, k, result)
            undo = function() { return Store.setVariantText(mid, k, beforeText) }
        }
        if (err) {          // shown in place (Store says it); the sheet stays open with the value as typed
            saveError = err
            return
        }
        Store.note(qsTr("Saved %1").arg(t), undo)
        close()
    }
    onWorkChanged: saveError = ""
    onDraftChanged: saveError = ""
    function focusFirst() {
        var f = formLoader.item && formLoader.item.firstField ? formLoader.item.firstField : null
        if (asText) f = textArea
        if (f) f.forceActiveFocus(Qt.TabFocusReason)
    }
    onOpened: {
        if (demo === "save-error") {
            work = start.map(function(p) { return [p[0], p[0] === "RIPPLE" ? 135 : p[1]] })
            Qt.callLater(function() { ed.saveError = qsTr("Couldn’t save %1: GSettings didn’t take the value. Your change is still here; try again or cancel.").arg(ed.title) })
        }
        if (demo === "text" || demo === "invalid") {
            draft = GV.pretty(type, start)
            if (demo === "invalid") draft = draft.replace(/: 130/, ": 13O")
            asText = true
        }
        Qt.callLater(focusFirst)
    }

    // How to edit: the form, or GLib's text. Beside the title, out of the way of the form.
    headerExtra: [
        Segmented {
            id: modeSwitch
            visible: ed.form !== ""
            model: [["form", qsTr("Form")], ["text", qsTr("Text")]]
            current: ed.asText ? "text" : "form"
            accessibleName: qsTr("Edit %1 as").arg(ed.title)
            enabled: ed.asText ? GV.parse(ed.type, ed.draft).ok : ed.badCount === 0
            onActivated: function(v) { ed.showText(v === "text") }
        }
    ]

    Loader {
        id: formLoader
        width: parent.width
        active: !ed.asText && ed.form !== ""
        visible: active
        sourceComponent: ed.form === "numbers" ? numbersC
                       : ed.form === "override-number" ? overrideNumberC
                       : ed.form === "override-colour" ? overrideColourC
                       : ed.form === "entries" ? entriesC
                       : ed.form === "toggles" ? togglesC
                       : ed.form === "presets" ? presetsC : null
    }

    // ---- text: GLib's notation, checked as you type -------------------------------------------
    Column {
        width: parent.width
        visible: ed.asText
        spacing: Theme.s2
        Rectangle {
            id: textBox
            width: parent.width
            height: Math.min(Math.max(textArea.implicitHeight, 5 * mono.height) + 2 * Theme.s3, 15 * mono.height)
            radius: Theme.radiusControl
            color: Theme.well
            border.width: textArea.activeFocus || !ed.check.ok ? 2 : Theme.hairline
            border.color: !ed.check.ok ? Theme.danger : textArea.activeFocus ? Theme.focusRing : Theme.controlEdge
            FontMetrics { id: mono; font.family: Theme.monoFamily; font.pixelSize: Theme.bodySize - 1 }
            Flickable {
                id: textFlick
                anchors.fill: parent
                anchors.margins: 2
                clip: true
                contentWidth: width
                contentHeight: textArea.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                T.TextArea.flickable: T.TextArea {
                    id: textArea
                    text: ed.draft
                    onTextChanged: if (text !== ed.draft) ed.draft = text
                    leftPadding: Theme.s3
                    rightPadding: Theme.s3
                    topPadding: Theme.s3 - 2
                    bottomPadding: Theme.s3 - 2
                    wrapMode: TextEdit.WrapAnywhere
                    color: Theme.fg
                    selectionColor: Theme.accentFill
                    selectedTextColor: Theme.onAccent
                    font.family: Theme.monoFamily
                    font.pixelSize: Theme.bodySize - 1
                    selectByMouse: true
                    persistentSelection: false
                    Accessible.name: qsTr("%1, as text").arg(ed.title)
                    Accessible.description: ed.check.ok ? qsTr("GLib notation, type %1").arg(ed.type) : errorLine.text
                    Keys.onPressed: function(e) {
                        if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && (e.modifiers & Qt.ControlModifier)) {
                            ed.save(); e.accepted = true
                        }
                    }
                }
            }
        }
        Row {
            width: parent.width
            spacing: Theme.s2
            visible: !ed.check.ok
            Icon { id: errIcon; name: "circle-alert"; size: 16; color: Theme.danger; anchors.verticalCenter: parent.verticalCenter }
            Label {
                id: errorLine
                width: parent.width - errIcon.width - Theme.s2
                text: ed.check.ok ? "" : qsTr("Line %1, column %2: %3.").arg(ed.check.line).arg(ed.check.column).arg(ed.check.error)
                color: Theme.danger
                wrapMode: Text.Wrap
            }
        }
        Label {
            width: parent.width
            visible: ed.check.ok
            text: qsTr("Written as GLib reads it (type %1). Strings in quotes, lists in [ ], groups in ( ). Ctrl+Enter saves.").arg(ed.type)
            role: "caption"
            dim: true
            wrapMode: Text.Wrap
        }
    }

    // ---- Elite's default ------------------------------------------------------------------------
    Item {
        width: parent.width
        height: Math.max(defaultLabel.height, useDefaultButton.height)
        Label {
            id: defaultLabel
            width: parent.width - useDefaultButton.width - Theme.s3
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Elite default: %1").arg(Store.structuredSummary(ed.spec, ed.spec["default"]))
            role: "caption"
            dim: true
            wrapMode: Text.Wrap
        }
        Button {
            id: useDefaultButton
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            kind: "plain"
            text: qsTr("Use default")
            enabled: !ed.atDefault
            Accessible.name: qsTr("Use Elite’s default for %1").arg(ed.title)
            onClicked: ed.useDefault()
        }
    }
    // The bridge refused the value: its sentence, in place, until the value changes again.
    Row {
        width: parent.width
        spacing: Theme.s2
        visible: ed.saveError !== ""
        Icon { id: saveErrIcon; name: "circle-alert"; size: 16; color: Theme.danger; anchors.verticalCenter: parent.verticalCenter }
        Label {
            objectName: "editor-save-error"
            width: parent.width - saveErrIcon.width - Theme.s2
            text: ed.saveError
            color: Theme.danger
            wrapMode: Text.Wrap
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
    }
    // Results and errors, said to a screen reader as they happen.
    Item {
        id: voice
        width: 1; height: 0
        Accessible.role: Accessible.StatusBar
        function say(t) { voice.Accessible.announce(t) }
        Timer {
            id: errorSay
            interval: 900
            onTriggered: if (!ed.check.ok) voice.say(errorLine.text)
        }
        Connections {
            target: ed
            function onDraftChanged() { errorSay.restart() }
        }
    }

    footer: [
        Button {
            text: qsTr("Cancel")
            onClicked: ed.close()
        },
        Button {
            objectName: "editor-save"
            kind: "primary"
            text: qsTr("Save")
            enabled: ed.check.ok && ed.changed
            Accessible.name: qsTr("Save %1").arg(ed.title)
            onClicked: ed.save()
        }
    ]

    // ---- the forms --------------------------------------------------------------------------------

    // Numbers by name: Dash to Panel's per-animation values, Spawn's grid icon size.
    Component {
        id: numbersC
        Column {
            id: numbers
            property Item firstField: rep.count > 0 ? rep.itemAt(0).field : null
            readonly property string vt: ed.type.charAt(3)
            readonly property var keys: {
                var ks = [], add = function(p) { for (var i = 0; i < p.length; i++) if (ks.indexOf(p[i][0]) < 0) ks.push(p[i][0]) }
                add(ed.dflt || []); add(ed.start || []); add(ed.work || [])
                return ks
            }
            readonly property string inUse: ed.extra.inUseKey ? String(Store.value(ed.moduleId, ed.extra.inUseKey)) : ""
            width: parent.width
            spacing: 0
            Label {
                width: parent.width
                visible: text !== ""
                text: ed.extra.hint || ""
                dim: true
                wrapMode: Text.Wrap
                bottomPadding: Theme.s3
            }
            Card {
                width: parent.width
                height: list.height
                Column {
                    id: list
                    width: parent.width
                    Repeater {
                        id: rep
                        // A count, not the list: a changed value keeps every row (and the focus in it) alive.
                        model: numbers.keys.length
                        Item {
                            id: line
                            required property int index
                            readonly property string modelData: numbers.keys[index] || ""
                            property alias field: nf
                            width: list.width
                            height: Math.max(Theme.controlHeight + 2 * Theme.s3, names.height + 2 * Theme.s3)
                            Column {
                                id: names
                                x: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - nf.width - 2 * Theme.s4 - Theme.s3
                                spacing: 2
                                Row {
                                    spacing: Theme.s2
                                    Label { text: SI.keyName(line.modelData); anchors.verticalCenter: parent.verticalCenter }
                                    Rectangle {
                                        visible: numbers.inUse === line.modelData
                                        width: inUseText.implicitWidth + 12
                                        height: inUseText.implicitHeight + 2
                                        radius: height / 2
                                        color: Theme.softWash
                                        anchors.verticalCenter: parent.verticalCenter
                                        Label { id: inUseText; anchors.centerIn: parent; text: qsTr("In use"); role: "caption"; color: Theme.accentText }
                                    }
                                }
                                Label {
                                    width: parent.width
                                    visible: text !== ""
                                    text: nf.error
                                    role: "caption"
                                    color: Theme.danger
                                    wrapMode: Text.Wrap
                                }
                            }
                            NumberField {
                                id: nf
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                objectName: "number-" + line.modelData
                                vtype: numbers.vt
                                unit: ed.extra.unit || ""
                                emptyValue: ed.extra.empty !== undefined ? ed.extra.empty : null
                                emptyText: ed.extra.emptyText || qsTr("Not set")
                                defaultWords: {
                                    var d = GV.get(ed.dflt || [], line.modelData)
                                    if (d === undefined || d === null) return ""
                                    if (ed.extra.empty !== undefined && d === ed.extra.empty) return emptyText
                                    return Store.withUnit(Store.numText(d), ed.extra.unit || "")
                                }
                                value: { var v = GV.get(ed.work || [], line.modelData); return v === undefined ? null : v }
                                accessibleName: Store.named(qsTr("%1, %2").arg(SI.keyName(line.modelData)).arg(ed.title), ed.extra.unit, false)
                                showError: ed.demo === "field-error" && line.index === 1
                                onBadChanged: ed.setBad(line.modelData, bad)
                                onEdited: function(v) {
                                    var out = [], found = false
                                    for (var i = 0; i < ed.work.length; i++) {
                                        if (ed.work[i][0] !== line.modelData) { out.push(ed.work[i]); continue }
                                        found = true
                                        if (v !== null) out.push([line.modelData, v])
                                    }
                                    if (!found && v !== null) out.push([line.modelData, v])
                                    ed.work = out
                                }
                            }
                            Rectangle {
                                visible: line.index < rep.count - 1
                                anchors.bottom: parent.bottom
                                x: Theme.s4
                                width: parent.width - Theme.s4
                                height: Theme.hairline
                                color: Theme.divider
                            }
                        }
                    }
                }
            }
        }
    }

    // (bi): Spawn's own value, or its theme's.
    Component {
        id: overrideNumberC
        Card {
            property Item firstField: sw
            width: parent ? parent.width : 400
            height: col.height
            Column {
                id: col
                width: parent.width
                SwitchLine {
                    id: sw
                    text: ed.extra.on || qsTr("Use your own value")
                    caption: ed.work[0] ? "" : qsTr("Off: Spawn uses its theme’s value.")
                    checked: ed.work[0]
                    last: false
                    onToggled: ed.work = [checked, ed.work[1]]
                }
                Item {
                    width: parent.width
                    height: Theme.controlHeight + 2 * Theme.s3
                    opacity: ed.work[0] ? 1 : 0.45
                    Label { x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; text: ed.extra.label || qsTr("Value") }
                    Stepper {
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        enabled: ed.work[0]
                        from: ed.extra.min !== undefined ? ed.extra.min : 0
                        to: ed.extra.max !== undefined ? ed.extra.max : 999
                        value: ed.work[1]
                        // Elite's own value, when Elite's default sets one (not when it uses the theme's).
                        defaultValue: ed.dflt && ed.dflt[0] ? ed.dflt[1] : undefined
                        unit: ed.extra.unit || ""
                        accessibleName: Store.named(qsTr("%1, %2").arg(ed.extra.label || qsTr("Value")).arg(ed.title), ed.extra.unit, false)
                        onValueModified: ed.work = [ed.work[0], value]
                    }
                }
            }
        }
    }

    // (bs): Spawn's own colour, or its theme's.
    Component {
        id: overrideColourC
        Column {
            id: oc
            property Item firstField: sw
            readonly property var c: Css.parse(ed.work[1]) || { r: 0, g: 0, b: 0, a: 1 }
            width: parent ? parent.width : 400
            spacing: Theme.s4
            Card {
                width: parent.width
                height: ocCol.height
                Column {
                    id: ocCol
                    width: parent.width
                    SwitchLine {
                        id: sw
                        text: qsTr("Use your own color")
                        caption: ed.work[0] ? "" : qsTr("Off: Spawn uses its theme’s color.")
                        checked: ed.work[0]
                        last: false
                        onToggled: ed.work = [checked, ed.work[1]]
                    }
                    Item {
                        width: parent.width
                        height: Theme.controlHeight + 2 * Theme.s3
                        opacity: ed.work[0] ? 1 : 0.45
                        Label { x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Color") }
                        ColorWell {
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.s4
                            anchors.verticalCenter: parent.verticalCenter
                            enabled: ed.work[0]
                            value: Css.hex(oc.c)
                            accessibleName: qsTr("Color, %1").arg(ed.title)
                            onPicked: function(v) {
                                var p = Css.parse(v)
                                ed.work = [ed.work[0], Css.text({ r: p.r, g: p.g, b: p.b, a: oc.c.a > 0 ? oc.c.a : 1 })]
                            }
                        }
                        Rectangle {
                            anchors.bottom: parent.bottom
                            x: Theme.s4
                            width: parent.width - Theme.s4
                            height: Theme.hairline
                            color: Theme.divider
                        }
                    }
                    Item {
                        width: parent.width
                        height: Theme.controlHeight + 2 * Theme.s3
                        opacity: ed.work[0] ? 1 : 0.45
                        Label { x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Opacity") }
                        Slider {
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.s4
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(280, parent.width * 0.55)
                            enabled: ed.work[0]
                            from: 0; to: 100; stepSize: 1
                            value: Math.round(oc.c.a * 100)
                            accessibleName: qsTr("Opacity, %1, percent").arg(ed.title)
                            format: function(x) { return Math.round(x) + "%" }
                            onMoved: function(x) {
                                var n = { r: oc.c.r, g: oc.c.g, b: oc.c.b, a: Math.round(x) / 100 }
                                ed.work = [ed.work[0], Css.text(n)]
                            }
                        }
                        Rectangle {
                            anchors.bottom: parent.bottom
                            x: Theme.s4
                            width: parent.width - Theme.s4
                            height: Theme.hairline
                            color: Theme.divider
                        }
                    }
                    Item {
                        width: parent.width
                        height: Theme.controlHeight + 2 * Theme.s3 + (cssErr.visible ? cssErr.height + 2 : 0)
                        opacity: ed.work[0] ? 1 : 0.45
                        Column {
                            x: Theme.s4
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - cssField.width - 2 * Theme.s4 - Theme.s3
                            Label { text: qsTr("As CSS") }
                            Label {
                                id: cssErr
                                width: parent.width
                                visible: cssField.bad
                                text: qsTr("Use rgb(), rgba(), #RRGGBB or transparent.")
                                role: "caption"
                                color: Theme.danger
                                wrapMode: Text.Wrap
                            }
                        }
                        Field {
                            id: cssField
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.s4
                            anchors.verticalCenter: parent.verticalCenter
                            width: 230
                            mono: true
                            enabled: ed.work[0]
                            // Filled in from the value when it changes from outside, never written back
                            // while typing (see NumberField).
                            readonly property string shown: ed.work[1]
                            property bool typing: false
                            onShownChanged: if (!typing) text = shown
                            Component.onCompleted: text = shown
                            bad: !Css.valid(text)
                            accessibleName: qsTr("%1 as CSS").arg(ed.title)
                            description: bad ? cssErr.text : ""
                            onBadChanged: ed.setBad("css", bad)
                            onTextEdited: {
                                typing = true
                                if (Css.valid(text)) ed.work = [ed.work[0], text.trim()]
                                typing = false
                            }
                        }
                    }
                }
            }
            // How it looks: the colour over a checkerboard, so transparency shows.
            Row {
                spacing: Theme.s3
                Rectangle {
                    width: 64; height: 32; radius: Theme.radiusControl
                    clip: true
                    color: "#ffffff"
                    border.width: Theme.hairline
                    border.color: Theme.edge
                    Grid {
                        anchors.fill: parent
                        columns: 8
                        Repeater {
                            model: 32
                            Rectangle { required property int index; width: 8; height: 8; color: (index + Math.floor(index / 8)) % 2 ? "#c8ccd2" : "#ffffff" }
                        }
                    }
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: Css.qt(oc.c); opacity: ed.work[0] ? 1 : 0.35 }
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: "transparent"; border.width: Theme.hairline; border.color: Theme.edge }
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    text: ed.work[0] ? Css.words(ed.work[1]) : qsTr("Theme’s color")
                    dim: true
                }
            }
        }
    }

    // aa{ss}: Spawn's shortcut lists, menus and pinned apps, by name, in order.
    Component {
        id: entriesC
        ListEditor {
            id: le
            property Item firstField: null
            width: parent ? parent.width : 400
            ordered: true
            unique: false
            describe: function(tok) { return Store.spawnEntry(JSON.parse(tok)) }
            values: (ed.work || []).map(function(p) { return JSON.stringify(p) })
            choiceList: { Store.revision; return Store.spawnEntryChoices(ed.key, ed.work || []) }
            accessibleName: ed.title
            addLabel: ed.key === "pinned-apps" ? qsTr("Pin an app") : ed.key === "context-menu-items" ? qsTr("Add to the menu") : qsTr("Add a shortcut")
            onChanged: function(vals) { ed.work = vals.map(function(t) { return JSON.parse(t) }) }
            Component.onCompleted: firstField = le.children[0]
        }
    }

    // a(ib): named switches, in display order.
    Component {
        id: togglesC
        Column {
            id: tg
            property Item firstField: rep2.count > 0 ? rep2.itemAt(0).sw : null
            width: parent ? parent.width : 400
            spacing: Theme.s3
            function move(i, d) {
                var j = i + d
                if (j < 0 || j >= ed.work.length) return
                moveTo(i, j, true)
            }
            function moveTo(i, j, byKeys) {
                if (i === j || j < 0 || j >= ed.work.length) return
                var l = ed.work.slice(), t = l.splice(i, 1)[0]
                l.splice(j, 0, t)
                ed.work = l
                if (byKeys) Qt.callLater(function() { var it = rep2.itemAt(j); if (it) it.sw.forceActiveFocus(Qt.TabFocusReason) })
                voice.say(qsTr("%1 moved to %2 of %3").arg(SI.toggleName(ed.key, l[j][0])).arg(j + 1).arg(l.length))
            }
            // Dragging a row, as in every ordered list: the others step aside, a slot shows where it lands.
            property int dragFrom: -1
            property int dropTo: -1
            property real dragDy: 0
            Label {
                width: parent.width
                text: ed.key === "power-options" ? qsTr("Shown in this order in Spawn’s menu. Drag a row, or use Alt with the up or down arrow, to move it.")
                                                 : qsTr("Shown on Spawn’s start view in this order. Drag a row, or use Alt with the up or down arrow, to move it.")
                dim: true
                wrapMode: Text.Wrap
            }
            Card {
                width: parent.width
                height: tcol.height
                Rectangle {   // the slot a dragged row lands in
                    visible: tg.dropTo >= 0
                    x: Theme.s2
                    y: tg.dropTo * (Theme.controlHeight + 2 * Theme.s3) + 3
                    width: parent.width - 2 * Theme.s2
                    height: Theme.controlHeight + 2 * Theme.s3 - 6
                    radius: Theme.radiusControl
                    color: Theme.alpha(Theme.accentControl, 0.08)
                    border.width: Math.max(1.5, Theme.hairline)
                    border.color: Theme.accentControl
                }
                Column {
                    id: tcol
                    objectName: "toggle-rows"
                    width: parent.width
                    Repeater {
                        id: rep2
                        // A count, not the list: switching or moving a row keeps every row (and the focus) alive.
                        model: ed.work ? ed.work.length : 0
                        Item {
                            id: tl
                            required property int index
                            readonly property var modelData: (ed.work && ed.work[index]) || ["", false]
                            property alias sw: s
                            readonly property string name: SI.toggleName(ed.key, modelData[0])
                            readonly property bool lifted: tg.dragFrom === index
                            readonly property real shift: {
                                var f = tg.dragFrom, t = tg.dropTo
                                if (f < 0 || lifted || t < 0) return 0
                                if (t < f && index >= t && index < f) return height
                                if (t > f && index > f && index <= t) return -height
                                return 0
                            }
                            width: tcol.width
                            height: Theme.controlHeight + 2 * Theme.s3
                            z: lifted ? 2 : 0
                            transform: Translate {
                                y: tl.lifted ? tg.dragDy : tl.shift
                                Behavior on y { enabled: !tl.lifted && tg.dragFrom >= 0; NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
                            }
                            Rectangle {
                                visible: tl.lifted
                                x: Theme.s2; y: 4
                                width: parent.width - 2 * Theme.s2; height: parent.height - 4
                                radius: Theme.radiusControl
                                color: Theme.alpha(Theme.shade, Theme.dark ? 0.5 : 0.16)
                            }
                            Rectangle {
                                visible: tl.lifted
                                x: Theme.s2; y: 1
                                width: parent.width - 2 * Theme.s2; height: parent.height - 2
                                radius: Theme.radiusControl
                                color: Theme.floating
                                border.width: Theme.hairline
                                border.color: Theme.edge
                            }
                            DragHandler {
                                target: null
                                xAxis.enabled: false
                                enabled: rep2.count > 1
                                cursorShape: active ? Qt.ClosedHandCursor : Qt.ArrowCursor
                                onActiveChanged: {
                                    if (active) { tg.dragFrom = tl.index; tg.dragDy = 0; tg.dropTo = tl.index }
                                    else {
                                        var f = tg.dragFrom, t = tg.dropTo
                                        tg.dragFrom = -1; tg.dropTo = -1; tg.dragDy = 0
                                        if (t >= 0) tg.moveTo(f, t, false)
                                    }
                                }
                                onCentroidChanged: {
                                    if (!active) return
                                    tg.dragDy = centroid.scenePosition.y - centroid.scenePressPosition.y
                                    var p = tcol.mapFromItem(null, centroid.scenePosition.x, centroid.scenePosition.y)
                                    tg.dropTo = Math.max(0, Math.min(rep2.count - 1, Math.floor(p.y / tl.height)))
                                }
                            }
                            Icon {
                                id: tgrip
                                x: Theme.s3
                                anchors.verticalCenter: parent.verticalCenter
                                name: "grip-vertical"
                                size: 16
                                color: Theme.fgDim
                                HoverHandler { cursorShape: Qt.OpenHandCursor }
                            }
                            Label { x: tgrip.x + tgrip.width + Theme.s2; anchors.verticalCenter: parent.verticalCenter; text: tl.name }
                            Row {
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: Theme.s1
                                IconButton {
                                    width: 28; height: 28; iconName: "arrow-up"; iconSize: 15
                                    focusPolicy: Qt.NoFocus
                                    enabled: tl.index > 0
                                    text: qsTr("Move %1 up").arg(tl.name)
                                    anchors.verticalCenter: parent.verticalCenter
                                    onClicked: tg.move(tl.index, -1)
                                }
                                IconButton {
                                    width: 28; height: 28; iconName: "arrow-down"; iconSize: 15
                                    focusPolicy: Qt.NoFocus
                                    enabled: tl.index < rep2.count - 1
                                    text: qsTr("Move %1 down").arg(tl.name)
                                    anchors.verticalCenter: parent.verticalCenter
                                    onClicked: tg.move(tl.index, 1)
                                }
                                Item { width: Theme.s2; height: 1 }
                                Switch {
                                    id: s
                                    anchors.verticalCenter: parent.verticalCenter
                                    checked: tl.modelData[1]
                                    accessibleName: qsTr("Show %1").arg(tl.name)
                                    Accessible.description: qsTr("%1 of %2").arg(tl.index + 1).arg(rep2.count)
                                    onToggled: {
                                        var l = ed.work.slice()
                                        l[tl.index] = [tl.modelData[0], checked]
                                        ed.work = l
                                        checked = Qt.binding(function() { return tl.modelData[1] })
                                    }
                                    Keys.onPressed: function(e) {
                                        if (!(e.modifiers & Qt.AltModifier)) return
                                        if (e.key === Qt.Key_Up) { tg.move(tl.index, -1); e.accepted = true }
                                        else if (e.key === Qt.Key_Down) { tg.move(tl.index, 1); e.accepted = true }
                                    }
                                }
                            }
                            Rectangle {
                                visible: tl.index < rep2.count - 1
                                anchors.bottom: parent.bottom
                                x: Theme.s4
                                width: parent.width - Theme.s4
                                height: Theme.hairline
                                color: Theme.divider
                            }
                        }
                    }
                }
            }
        }
    }

    // aas, menu-themes: Spawn's saved colour presets, by name, with their colours.
    Component {
        id: presetsC
        Column {
            property Item firstField: pl.children[0]
            width: parent ? parent.width : 400
            spacing: Theme.s3
            Label {
                width: parent.width
                text: qsTr("Presets you can pick in Spawn’s settings. To change a preset’s colors, edit it as text.")
                dim: true
                wrapMode: Text.Wrap
            }
            ListEditor {
                id: pl
                width: parent.width
                ordered: true
                unique: false
                canAdd: false
                describe: function(tok) { return Store.presetInfo(JSON.parse(tok)) }
                values: (ed.work || []).map(function(p) { return JSON.stringify(p) })
                accessibleName: ed.title
                onChanged: function(vals) { ed.work = vals.map(function(t) { return JSON.parse(t) }) }
            }
        }
    }
}
