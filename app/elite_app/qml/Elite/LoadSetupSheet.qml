import QtQuick

// "Load this setup?": what a setup file you picked will change, module by module, before anything
// is written. Load makes this computer's Elite match the file; Undo in the toast puts it all back.
// Opened by App when the bridge has checked a file (Store.setupPending); closing it puts the file away.
Sheet {
    id: sheet
    objectName: "load-setup-sheet"
    readonly property var plan: Store.setupPending
    readonly property var changed: plan ? plan.modules.filter(function(m) { return m.changes > 0 || m.turn !== "" }) : []
    readonly property bool nothing: plan !== null && changed.length === 0 && !(point !== "" && stay > 0)
    property bool loading: false
    // One of Elite's own restore points on this computer, not a file: its name ("Before Spawn 1.9.0").
    readonly property string point: plan ? plan.restore : ""
    property bool restored: false                 // what was loaded last was a restore point (for the toast)
    signal loaded(string error, string summary)
    // What the toast says after loading: "6 settings changed, Extension List turned on".
    function summary() {
        var parts = [], on = [], off = []
        if (plan.changes > 0) parts.push(Store.plural(qsTr("%n setting(s) changed", "", plan.changes), plan.changes))
        for (var i = 0; i < plan.modules.length; i++) {
            if (plan.modules[i].turn === "on") on.push(plan.modules[i].name)
            else if (plan.modules[i].turn === "off") off.push(plan.modules[i].name)
        }
        if (on.length) parts.push(qsTr("%1 turned on").arg(Store.joinNames(on, 2)))
        if (off.length) parts.push(qsTr("%1 turned off").arg(Store.joinNames(off, 2)))
        return parts.join(", ")
    }
    // The modules whose colours and shapes won't be the setup's, because Fedora Glass works them out itself.
    readonly property string glass: plan ? Store.joinNames(plan.glass, 2) : ""
    // How many of those differ from the setup now, and the same in words.
    readonly property int stay: plan ? plan.stay : 0
    readonly property string stays: stay > 0
        ? Store.plural(qsTr("%n colour(s) or shape(s) of %1", "", stay), stay).arg(Store.joinNames(plan.stayIn, 2)) : ""
    title: point !== "" ? (nothing ? qsTr("Nothing has changed since") : qsTr("Go back to these settings?"))
         : nothing ? (stay > 0 ? qsTr("Nothing to change here") : qsTr("This setup matches yours")) : qsTr("Load this setup?")
    subtitle: !plan ? "" : Theme.tidy(
        point !== "" ? qsTr("%1, on %2.").arg(point).arg(plan.when) :
        plan.computer && plan.when ? qsTr("Saved on %1 on %2.").arg(plan.computer).arg(plan.when)
        : plan.when ? qsTr("Saved on %1.").arg(plan.when) : "")
    maxWidth: 560
    description: {
        if (!plan) return ""
        var out = point !== "" ? [subtitle] : [subtitle, qsTr("The file is %1.").arg(plan.path || plan.file)]
        if (hasCommands) out.push(warning)
        for (var i = 0; i < changed.length; i++) out.push(changed[i].name + ": " + rowLines(changed[i]).join(", ") + ".")
        return out.join(" ")
    }
    // A module's changes in words: what it sets, what goes back to Elite's defaults, on or off.
    function rowLines(m) {
        var out = []
        if (m.set.length) out.push(qsTr("Sets %1").arg(Store.joinNames(m.set, 3)))
        if (m.reset.length) out.push(Store.plural(qsTr("Puts %1 back to Elite’s default(s)", "", m.reset.length), m.reset.length)
                                     .replace("%1", Store.joinNames(m.reset, 3)))
        if (m.turn === "on") out.push(qsTr("Turns on"))
        else if (m.turn === "off") out.push(qsTr("Turns off"))
        return out
    }

    TextEdit {   // the file, in full, so you can tell it is the one you meant
        objectName: "setupFilePath"
        visible: text !== ""
        width: parent.width
        readOnly: true
        selectByMouse: true
        activeFocusOnTab: false
        text: sheet.plan && sheet.point === "" ? (sheet.plan.path || sheet.plan.file) : ""
        wrapMode: TextEdit.WrapAnywhere
        font.family: Theme.monoFamily
        font.pixelSize: Theme.captionSize
        color: Theme.fgDim
        selectionColor: Theme.selectionWash
        selectedTextColor: Theme.fg
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("The file is %1").arg(text)
    }
    Label {
        visible: sheet.nothing
        width: parent.width
        text: Theme.tidy(sheet.point !== "" ? qsTr("Your settings are the same as they were then, and the same modules are on.")
                         : sheet.stay > 0 ? qsTr("The only difference is %1, and Fedora Glass sets those itself on this computer. Loading it would change nothing.").arg(sheet.stays)
                                          : qsTr("Every setting in it is already the same here, and the same modules are on. Loading it would change nothing."))
    }
    // Menu entries that would run commands (Dash to Panel's menus, Spawn's lists), each with the name
    // it shows under: said first and plainly, before anything is written, every one whole and with nothing
    // hidden (setupfile.command_lines; a file with more than can be read here isn't loaded). It takes focus
    // first when the sheet opens, so a screen reader reads it before any button.
    readonly property bool hasCommands: !!plan && plan.commands.length > 0
    readonly property string warning: !hasCommands ? "" : qsTr("It adds menu entries that run commands when you pick them: %1. Load a setup only if you know where it came from.")
                                                         .arg(plan.commands.join("; "))
    FocusScope {
        id: warnBox
        objectName: "setupCommandsWarning"
        visible: sheet.hasCommands
        width: parent.width
        height: visible ? warnCol.implicitHeight : 0
        activeFocusOnTab: visible
        Accessible.role: Accessible.StaticText
        Accessible.name: sheet.warning
        Accessible.focusable: true
        Icon { id: warnIcon; name: "triangle-alert"; size: 18; color: Theme.warning; y: 1 }
        Column {
            id: warnCol
            anchors.left: warnIcon.right
            anchors.leftMargin: Theme.s2
            anchors.right: parent.right
            spacing: Theme.s1
            Label {
                width: parent.width
                text: qsTr("It adds menu entries that run commands when you pick them:")
                Accessible.ignored: true
            }
            Repeater {
                model: sheet.hasCommands ? sheet.plan.commands : []
                Text {
                    required property string modelData
                    width: warnCol.width
                    text: modelData
                    textFormat: Text.PlainText       // a command from a file: never markup, which could hide part of it
                    wrapMode: Text.WrapAnywhere
                    font.family: Theme.monoFamily
                    font.pixelSize: Theme.captionSize
                    color: Theme.fg
                    Accessible.ignored: true
                }
            }
            Label {
                width: parent.width
                dim: true
                text: qsTr("Load a setup only if you know where it came from.")
                Accessible.ignored: true
            }
        }
        FocusRing { target: warnBox; shown: warnBox.activeFocus; controlRadius: Theme.radiusControl }
    }
    Card {
        visible: sheet.changed.length > 0
        width: parent.width
        height: list.height
        Column {
            id: list
            width: parent.width
            Repeater {
                model: sheet.changed
                Item {
                    id: r
                    required property var modelData
                    required property int index
                    width: list.width
                    height: Math.max(56, texts.implicitHeight + 2 * Theme.s3)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: modelData.name + ". " + what.lines.join(". ")
                    ModuleIcon {
                        id: ri
                        x: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        module: Store.module(r.modelData.id)
                        size: 28
                    }
                    Column {
                        id: texts
                        anchors.left: ri.right
                        anchors.leftMargin: Theme.s3
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        Label { text: r.modelData.name; width: parent.width }
                        // What happens to this module, in words: the settings it sets, the ones that go
                        // back to Elite's defaults (the file doesn't list them), and on or off.
                        Repeater {
                            id: what
                            readonly property var lines: sheet.rowLines(r.modelData)
                            model: lines
                            Label {
                                required property string modelData
                                width: texts.width
                                role: "caption"
                                dim: true
                                text: modelData
                                Accessible.ignored: true
                            }
                        }
                    }
                    Rectangle {
                        visible: r.index < sheet.changed.length - 1
                        anchors.bottom: parent.bottom
                        x: Theme.s4 + 28 + Theme.s3
                        width: parent.width - x
                        height: Theme.hairline
                        color: Theme.divider
                    }
                }
            }
        }
    }
    Label {
        visible: !sheet.nothing
        width: parent.width
        role: "caption"
        dim: true
        text: {
            if (!sheet.plan) return ""
            var point = sheet.point !== "", s = ""
            if (sheet.changed.length === 0)
                s = qsTr("The only difference is %1. Fedora Glass works those out again, to fit how your desktop looks now.").arg(sheet.stays)
            else {
                s = point ? qsTr("Your settings go back to how they were.") : qsTr("Each module in the setup ends up as it was on the computer it came from.")
                if (sheet.glass !== "")
                    s += " " + (point ? qsTr("Fedora Glass works out its colours and shapes for %1 again, to fit how your desktop looks now.")
                                      : qsTr("Fedora Glass works out its colours and shapes for %1 on this computer itself.")).arg(sheet.glass)
            }
            s += " " + (point ? qsTr("Module versions stay as they are. You can undo this right after.") : qsTr("You can undo this right after."))
            var left = sheet.plan.skipped + sheet.plan.unknown
            if (left > 0)
                s += " " + Store.plural(qsTr("%n setting(s) or module(s) this Elite doesn’t have are left out.", "", left), left)
            return Theme.tidy(s)
        }
    }

    footer: [
        Button {
            kind: sheet.nothing ? "primary" : "secondary"
            text: sheet.nothing ? qsTr("Done") : qsTr("Cancel")
            onClicked: sheet.close()
        },
        Button {
            objectName: "load-setup-confirm"
            visible: !sheet.nothing
            // With commands in it, loading is a careful choice, not the obvious next step.
            kind: sheet.hasCommands ? "secondary" : "primary"
            text: sheet.hasCommands ? (sheet.point !== "" ? qsTr("Go back, with commands") : qsTr("Load, with commands"))
                                    : sheet.point !== "" ? qsTr("Go back") : qsTr("Load setup")
            busy: sheet.loading
            onClicked: {
                if (sheet.loading || !sheet.plan) return      // loaded already: a double click's second one
                sheet.loading = true
                var said = sheet.summary()
                sheet.restored = sheet.point !== ""
                var err = Store.loadSetup()
                sheet.loading = false
                sheet.close()
                sheet.loaded(err, said)
            }
        }
    ]
    onClosed: Store.cancelSetup()
}
