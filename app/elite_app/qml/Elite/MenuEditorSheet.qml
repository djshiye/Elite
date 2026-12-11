import QtQuick
import QtQuick.Templates as T
import "menus.js" as Menus

// The editor for a menu Elite edits as one list (Dash to Panel's right-click menu entries): a name
// and a command per entry, in order. A row can be dragged by its handle, or moved with Alt and the
// up or down arrow from either of its fields; each row has a Remove button. Every entry is checked
// as it is typed: it needs a name and a command, and a command can't use quotes, ~ or $VARIABLES,
// since Dash to Panel runs it without a shell, split at each space. A command whose program isn't installed is
// allowed, with a note: Dash to Panel leaves that entry out until it is. Nothing is written until
// Save; a menu kept in two lists is written in one change (Store does that). The rows are made
// once per entry and kept while it is edited or moved, so the focus stays where it is.
Sheet {
    id: ed
    property string moduleId
    property var spec: ({})
    property Item origin: null
    property string demo: ""                     // renders: "filled", "problems" or "save-error"
    readonly property var start: { Store.revision; return Store.value(moduleId, spec.key) || [] }
    readonly property var dflt: spec["default"] || []
    property var work: []
    property string saveError: ""
    // Per row: "", "blank" (left out when saved), "name", "command", "quotes" or "expand" (menus.js).
    readonly property var problems: work.map(function(e) { return Menus.problem(e) })
    readonly property int badCount: problems.filter(function(p) { return p !== "" && p !== "blank" }).length
    readonly property bool changed: !Menus.same(work, start)
    readonly property bool atDefault: Menus.same(work, dflt)
    readonly property bool hasTerminal: work.some(function(e) { return e[1] === Menus.TERMINAL })
    title: spec.title || ""
    subtitle: spec.subtitle || ""
    maxWidth: Math.round(660 * Math.max(1, Math.min(Theme.textScale, 1.4)))
    autoFocus: false
    returnFocus: origin

    function copy(l) { return l.map(function(e) { return [e[0], e[1]] }) }
    function setAt(i, which, text) {
        if (i < 0 || i >= work.length || work[i][which] === text) return
        var l = copy(work)
        l[i][which] = text
        work = l
    }
    function nameAt(i) { return i >= 0 && i < work.length && String(work[i][0]).trim() !== "" ? String(work[i][0]).trim() : qsTr("entry %1").arg(i + 1) }
    function add(entry) {
        var l = copy(work)
        l.push(entry)
        work = l
        var i = l.length - 1
        Qt.callLater(function() { var r = rows.itemAt(i); if (r) r.focusField(0) })
        voice.say(entry[1] === Menus.TERMINAL ? qsTr("Terminal added, entry %1 of %2").arg(i + 1).arg(l.length)
                                              : qsTr("New entry %1 of %2").arg(i + 1).arg(l.length))
    }
    function removeAt(i) {
        if (i < 0 || i >= work.length) return
        var name = nameAt(i), l = copy(work)
        l.splice(i, 1)
        work = l
        // The row at that place now holds the next entry; past the end, the one before, or Add.
        Qt.callLater(function() {
            if (l.length === 0) { addButton.forceActiveFocus(Qt.TabFocusReason); return }
            var r = rows.itemAt(Math.min(i, l.length - 1))
            if (r) r.focusField(2)
        })
        voice.say(qsTr("%1 removed").arg(name))
    }
    function moveTo(i, j, field) {
        if (i === j || i < 0 || j < 0 || i >= work.length || j >= work.length) return
        var l = copy(work), t = l.splice(i, 1)[0]
        l.splice(j, 0, t)
        work = l
        if (field >= 0) Qt.callLater(function() { var r = rows.itemAt(j); if (r) r.focusField(field) })
        voice.say(qsTr("%1 moved to %2 of %3").arg(nameAt(j)).arg(j + 1).arg(l.length))
    }
    function useDefault() {
        work = copy(dflt)
        voice.say(qsTr("Elite’s default is filled in. Save to keep it."))
        // "Use default" turns itself off: the focus goes to the first entry, not to the window.
        Qt.callLater(function() {
            var r = rows.itemAt(0)
            if (r) r.focusField(0)
            else addButton.forceActiveFocus(Qt.TabFocusReason)
        })
    }
    function save() {
        if (badCount > 0 || !changed) return
        var mid = moduleId, k = spec.key, t = spec.title, before = copy(start)
        var err = Store.setValue(mid, k, Menus.clean(work))
        if (err) { saveError = err; return }      // shown in place; the sheet stays open with the entries as typed
        Store.note(qsTr("Saved %1").arg(t), function() { Store.setValue(mid, k, before) })
        close()
    }
    onWorkChanged: saveError = ""
    onAboutToShow: {          // the entries are in place before the sheet shows, so it opens at its size
        work = copy(start)
        if (demo === "filled" || demo === "problems" || demo === "save-error")
            work = [[qsTr("Disks"), "gnome-disks"], [qsTr("Software"), "gnome-software --mode=updates"], [qsTr("Terminal"), Menus.TERMINAL]]
        if (demo === "problems")
            work = [[qsTr("Disks"), "gnome-disks"], ["", "gnome-logs"], [qsTr("Notes"), "\"gnome-text-editor\" ~/notes.txt"], [qsTr("Software"), "gnome-software --mode=updates"]]
    }
    onOpened: {
        if (demo === "save-error")
            Qt.callLater(function() { ed.saveError = qsTr("Couldn’t save %1: GSettings didn’t take the value. Your entries are still here; try again or cancel.").arg(ed.title) })
        Qt.callLater(function() {
            var r = rows.itemAt(0)
            if (r) r.focusField(0)
            else addButton.forceActiveFocus(Qt.TabFocusReason)
        })
    }

    Label {
        width: parent.width
        text: qsTr("Each entry shows its name in the menu and runs its command. Commands run without a shell, split at each space. Drag a row, or use Alt with the up or down arrow, to move it.")
        dim: true
        wrapMode: Text.Wrap
    }

    // ---- the entries ------------------------------------------------------------------------------
    Card {
        id: card
        objectName: "menu-entries"
        width: parent.width
        height: list.height
        visible: ed.work.length > 0
        Accessible.role: Accessible.List
        Accessible.name: ed.title
        Rectangle {   // the slot a dragged row lands in: where the rows that step aside leave room
            readonly property Item from: list.dragFrom >= 0 ? rows.itemAt(list.dragFrom) : null
            readonly property Item to: list.dropTo >= 0 ? rows.itemAt(list.dropTo) : null
            visible: !!from && !!to
            x: Theme.s2
            y: !from || !to ? 0 : list.dropTo <= list.dragFrom ? to.y + 3 : to.y + to.height - from.height + 3
            width: parent.width - 2 * Theme.s2
            height: from ? from.height - 6 : 0
            radius: Theme.radiusControl
            color: Theme.alpha(Theme.accentControl, 0.08)
            border.width: Math.max(1.5, Theme.hairline)
            border.color: Theme.accentControl
        }
        Column {
            id: list
            width: parent.width
            property int dragFrom: -1
            property int dropTo: -1
            property real dragDy: 0
            Repeater {
                id: rows
                // A count, not the list: typing, switching or moving keeps every row (and the focus) alive.
                model: ed.work.length
                Item {
                    id: line
                    required property int index
                    readonly property var entry: ed.work[index] || ["", ""]
                    readonly property string problem: ed.problems[index] || ""
                    readonly property bool terminal: entry[1] === Menus.TERMINAL
                    readonly property string program: Menus.program(entry[1])
                    readonly property bool editing: nameField.activeFocus || cmdField.activeFocus
                    readonly property bool missing: { Store.revision; return program !== "" && !Store.hasProgram(program) }
                    readonly property string label: ed.nameAt(index)
                    // Said once the row is left (a new row isn't wrong while it is being filled in);
                    // quotes as they are typed.
                    readonly property string error: problem === "quotes" ? qsTr("Remove the quotes: Dash to Panel would pass them on as part of the words.")
                                                  : problem === "expand" ? qsTr("Write paths in full: without a shell, ~ and $HOME aren’t filled in.")
                                                  : editing ? ""
                                                  : problem === "name" ? qsTr("Give this entry a name.")
                                                  : problem === "command" ? qsTr("Type the command to run.") : ""
                    readonly property string note: error !== "" || cmdField.activeFocus ? ""
                                                 : terminal ? qsTr("Opens the terminal chosen in GNOME’s settings.")
                                                 : missing ? qsTr("%1 isn’t installed, so Dash to Panel leaves this entry out.").arg(program) : ""
                    readonly property bool lifted: list.dragFrom === index
                    readonly property real shift: {
                        var f = list.dragFrom, t = list.dropTo
                        if (f < 0 || lifted || t < 0) return 0
                        var h = rows.itemAt(f) ? rows.itemAt(f).height : height
                        if (t < f && index >= t && index < f) return h
                        if (t > f && index > f && index <= t) return -h
                        return 0
                    }
                    // Wide enough: name and command side by side; else the command under the name.
                    readonly property bool stack: width - 120 < 380 * Theme.textScale
                    readonly property real fieldsX: rows.count > 1 ? grip.x + grip.width + Theme.s2 : Theme.s4
                    readonly property real fieldsW: width - fieldsX - remove.width - Theme.s3 - Theme.s2
                    readonly property real nameW: stack ? fieldsW : Math.round(fieldsW * 0.36)
                    width: list.width
                    height: Theme.s3 + nameField.height + (stack ? Theme.s2 + cmdField.height : 0)
                            + (msg.visible ? Theme.s2 + msg.height : 0) + Theme.s3
                    z: lifted ? 2 : 0
                    Accessible.role: Accessible.Grouping
                    Accessible.name: qsTr("%1, %2 of %3").arg(label).arg(index + 1).arg(rows.count)
                    transform: Translate {
                        y: line.lifted ? list.dragDy : line.shift
                        Behavior on y { enabled: !line.lifted && list.dragFrom >= 0; NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
                    }
                    // 0: the name, 1: the command (or the terminal button), 2: Remove.
                    function focusField(which) {
                        var it = which === 0 ? nameField : which === 1 ? (line.terminal ? termButton : cmdField) : remove
                        it.forceActiveFocus(Qt.TabFocusReason)
                    }
                    function keys(e, which) {
                        if (!(e.modifiers & Qt.AltModifier)) return
                        if (e.key === Qt.Key_Up) { ed.moveTo(line.index, line.index - 1, which); e.accepted = true }
                        else if (e.key === Qt.Key_Down) { ed.moveTo(line.index, line.index + 1, which); e.accepted = true }
                    }

                    Rectangle {   // lifted while dragged
                        visible: line.lifted
                        x: Theme.s2; y: 4
                        width: parent.width - 2 * Theme.s2; height: parent.height - 4
                        radius: Theme.radiusControl
                        color: Theme.alpha(Theme.shade, Theme.dark ? 0.5 : 0.16)
                    }
                    Rectangle {
                        visible: line.lifted
                        x: Theme.s2; y: 1
                        width: parent.width - 2 * Theme.s2; height: parent.height - 2
                        radius: Theme.radiusControl
                        color: Theme.floating
                        border.width: Theme.hairline
                        border.color: Theme.edge
                    }
                    Item {   // the handle: drag to move (the keys use Alt and the arrows)
                        id: grip
                        visible: rows.count > 1
                        x: Theme.s2
                        y: Theme.s3
                        width: 22
                        height: nameField.height
                        Icon { anchors.centerIn: parent; name: "grip-vertical"; size: 16; color: Theme.fgDim }
                        HoverHandler { cursorShape: dragger.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor }
                        DragHandler {
                            id: dragger
                            target: null
                            xAxis.enabled: false
                            onActiveChanged: {
                                if (active) { list.dragFrom = line.index; list.dragDy = 0; list.dropTo = line.index }
                                else {
                                    var f = list.dragFrom, t = list.dropTo
                                    list.dragFrom = -1; list.dropTo = -1; list.dragDy = 0
                                    if (t >= 0) ed.moveTo(f, t, -1)
                                }
                            }
                            onCentroidChanged: {
                                if (!active) return
                                list.dragDy = centroid.scenePosition.y - centroid.scenePressPosition.y
                                // The gap the pointer is over (rows differ in height: a note makes one taller),
                                // then the place the row takes there.
                                var p = list.mapFromItem(null, centroid.scenePosition.x, centroid.scenePosition.y), gap = rows.count
                                for (var i = 0; i < rows.count; i++) {
                                    var r = rows.itemAt(i)
                                    if (r && p.y < r.y + r.height / 2) { gap = i; break }
                                }
                                list.dropTo = gap > line.index ? gap - 1 : gap
                            }
                        }
                    }
                    Field {
                        id: nameField
                        objectName: "menu-name-" + line.index
                        x: line.fieldsX
                        y: Theme.s3
                        width: line.nameW
                        text: line.entry[0]
                        hint: qsTr("Name")
                        bad: line.error !== "" && line.problem === "name"
                        accessibleName: qsTr("Name of entry %1 of %2").arg(line.index + 1).arg(rows.count)
                        Accessible.description: line.problem === "name" ? qsTr("Give this entry a name.") : ""
                        onTextEdited: ed.setAt(line.index, 0, text)
                        Keys.onPressed: function(e) {
                            line.keys(e, 0)
                            if (!e.accepted && (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !(e.modifiers & Qt.ControlModifier)) {
                                line.focusField(1); e.accepted = true
                            }
                        }
                    }
                    Field {
                        id: cmdField
                        objectName: "menu-command-" + line.index
                        visible: !line.terminal
                        x: line.stack ? line.fieldsX : nameField.x + nameField.width + Theme.s2
                        y: line.stack ? nameField.y + nameField.height + Theme.s2 : Theme.s3
                        width: line.stack ? line.fieldsW : line.fieldsW - line.nameW - Theme.s2
                        mono: true
                        text: line.terminal ? "" : line.entry[1]
                        hint: qsTr("Command")
                        bad: line.error !== "" && line.problem !== "name"
                        accessibleName: qsTr("Command for %1").arg(line.label)
                        Accessible.description: line.error !== "" ? line.error : line.note
                        onTextEdited: ed.setAt(line.index, 1, text)
                        Keys.onPressed: function(e) { line.keys(e, 1) }
                    }
                    T.Button {   // the default terminal: Dash to Panel's own word for it, shown as what it is
                        id: termButton
                        objectName: "menu-terminal-" + line.index
                        visible: line.terminal
                        x: cmdField.x
                        y: cmdField.y
                        width: cmdField.width
                        height: Theme.controlHeight
                        focusPolicy: Qt.StrongFocus
                        hoverEnabled: true
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Command for %1: the default terminal").arg(line.label)
                        Accessible.description: qsTr("Press to type a command instead.")
                        onClicked: {
                            ed.setAt(line.index, 1, "")
                            Qt.callLater(function() { cmdField.forceActiveFocus(Qt.TabFocusReason) })
                        }
                        Keys.onPressed: function(e) { line.keys(e, 1) }
                        background: Rectangle {
                            radius: Theme.radiusControl
                            color: termButton.hovered ? Theme.over(Theme.hover, Theme.well) : Theme.well
                            border.width: Theme.hairline
                            border.color: Theme.controlEdge
                        }
                        contentItem: Item {
                            Icon { id: termIcon; x: Theme.s3 - termButton.leftPadding; anchors.verticalCenter: parent.verticalCenter; name: "terminal"; size: 15; color: Theme.fgDim }
                            Label {
                                x: termIcon.x + termIcon.width + Theme.s2
                                width: change.x - x - Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Default terminal")
                                elide: Text.ElideRight
                                wrapMode: Text.NoWrap
                            }
                            Label {
                                id: change
                                x: parent.width - width - (Theme.s3 - termButton.rightPadding)
                                anchors.verticalCenter: parent.verticalCenter
                                text: qsTr("Change")
                                role: "caption"
                                strong: true
                                color: Theme.accentText
                            }
                        }
                        FocusRing { target: termButton }
                    }
                    IconButton {
                        id: remove
                        objectName: "menu-remove-" + line.index
                        x: line.width - width - Theme.s3
                        y: Theme.s3 + (nameField.height - height) / 2
                        width: 32; height: 32
                        iconName: "x"
                        iconSize: 15
                        text: qsTr("Remove %1").arg(line.label)
                        onClicked: ed.removeAt(line.index)
                        Keys.onPressed: function(e) { line.keys(e, 2) }
                    }
                    Row {   // what's wrong (red), or a note (the terminal; a program that isn't installed)
                        id: msg
                        x: line.fieldsX
                        y: (line.stack ? cmdField.y + cmdField.height : nameField.y + nameField.height) + Theme.s2
                        width: line.fieldsW
                        spacing: Theme.s2
                        visible: line.error !== "" || line.note !== ""
                        Icon {
                            id: msgIcon
                            name: line.error !== "" ? "circle-alert" : line.missing && !line.terminal ? "info" : "terminal"
                            size: 14
                            color: line.error !== "" ? Theme.danger : Theme.fgDim
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Label {
                            width: parent.width - msgIcon.width - Theme.s2
                            text: line.error !== "" ? line.error : line.note
                            role: "caption"
                            color: line.error !== "" ? Theme.danger : Theme.fgDim
                            wrapMode: Text.Wrap
                            Accessible.ignored: true
                        }
                    }
                    Rectangle {
                        visible: line.index < rows.count - 1 && !line.lifted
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
    Label {
        width: parent.width
        visible: ed.work.length === 0
        text: qsTr("No entries. Dash to Panel’s own entries still show in the menu.")
        dim: true
        wrapMode: Text.Wrap
    }
    Flow {
        width: parent.width
        spacing: Theme.s2
        Button {
            id: addButton
            objectName: "menu-add"
            kind: "plain"
            iconName: "plus"
            text: qsTr("Add an entry")
            Accessible.name: qsTr("Add an entry to %1").arg(ed.title)
            onClicked: ed.add(["", ""])
        }
        Button {
            objectName: "menu-add-terminal"
            visible: !ed.hasTerminal
            kind: "plain"
            iconName: "terminal"
            text: qsTr("Add your terminal")
            Accessible.description: qsTr("An entry that opens the terminal chosen in GNOME’s settings")
            onClicked: ed.add([qsTr("Terminal"), Menus.TERMINAL])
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
            text: qsTr("Elite default: %1").arg(Store.menuSummary(ed.dflt))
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
    // The bridge refused the value: its sentence, in place, until the entries change again.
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
    Item {   // moves, removals and additions, said to a screen reader
        id: voice
        width: 1; height: 0
        Accessible.role: Accessible.StatusBar
        function say(t) { voice.Accessible.announce(t) }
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
            enabled: ed.badCount === 0 && ed.changed
            Accessible.name: qsTr("Save %1").arg(ed.title)
            Accessible.description: ed.badCount > 0 ? qsTr("Fix the entries marked in red first.") : ""
            onClicked: ed.save()
        }
    ]
}
