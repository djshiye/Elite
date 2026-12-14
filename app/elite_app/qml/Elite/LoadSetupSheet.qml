import QtQuick

// "Load this setup?": what a setup file you picked will change, module by module, before anything
// is written. Load makes this computer's Elite match the file; Undo in the toast puts it all back.
// Opened by App when the bridge has checked a file (Store.setupPending); closing it puts the file away.
Sheet {
    id: sheet
    objectName: "load-setup-sheet"
    readonly property var plan: Store.setupPending
    readonly property var changed: plan ? plan.modules.filter(function(m) { return m.changes > 0 || m.turn !== "" }) : []
    readonly property bool nothing: plan !== null && changed.length === 0
    property bool loading: false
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
    title: nothing ? qsTr("This setup matches yours") : qsTr("Load this setup?")
    subtitle: !plan ? "" : Theme.tidy(
        plan.computer && plan.when ? qsTr("Saved on %1 on %2.").arg(plan.computer).arg(plan.when)
        : plan.when ? qsTr("Saved on %1.").arg(plan.when) : "")
    maxWidth: 560

    TextEdit {   // the file, in full, so you can tell it is the one you meant
        objectName: "setupFilePath"
        visible: text !== ""
        width: parent.width
        readOnly: true
        selectByMouse: true
        activeFocusOnTab: false
        text: sheet.plan ? (sheet.plan.path || sheet.plan.file) : ""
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
        text: Theme.tidy(qsTr("Every setting in it is already the same here, and the same modules are on. Loading it would change nothing."))
    }
    // Menu entries that would run commands (Dash to Panel's menus, Spawn's lists): said first and
    // plainly, before anything is written.
    Item {
        visible: !!sheet.plan && sheet.plan.commands.length > 0
        width: parent.width
        height: visible ? warnText.implicitHeight : 0
        Accessible.role: Accessible.StaticText
        Accessible.name: warnText.text
        Icon { id: warnIcon; name: "triangle-alert"; size: 18; color: Theme.warning; y: 1 }
        Label {
            id: warnText
            anchors.left: warnIcon.right
            anchors.leftMargin: Theme.s2
            anchors.right: parent.right
            text: !sheet.plan ? "" : Theme.tidy(qsTr("It adds menu entries that run commands when you pick them: %1. Load a setup only if you know where it came from.")
                                                .arg(sheet.plan.commands.join(", ")))
        }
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
                            readonly property var lines: {
                                var m = r.modelData, out = []
                                if (m.set.length) out.push(qsTr("Sets %1").arg(Store.joinNames(m.set, 3)))
                                if (m.reset.length) out.push(Store.plural(qsTr("Puts %1 back to Elite’s default(s)", "", m.reset.length), m.reset.length)
                                                             .replace("%1", Store.joinNames(m.reset, 3)))
                                if (m.turn === "on") out.push(qsTr("Turns on"))
                                else if (m.turn === "off") out.push(qsTr("Turns off"))
                                return out
                            }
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
            var s = qsTr("Each module in the setup ends up exactly as it was on the computer it came from. You can undo this right after.")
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
            kind: "primary"
            text: qsTr("Load setup")
            busy: sheet.loading
            onClicked: {
                if (sheet.loading) return
                sheet.loading = true
                var said = sheet.summary()
                var err = Store.loadSetup()
                sheet.loading = false
                sheet.close()
                sheet.loaded(err, said)
            }
        }
    ]
    onClosed: Store.cancelSetup()
}
