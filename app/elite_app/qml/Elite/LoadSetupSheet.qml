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
    signal loaded(string error)
    title: nothing ? qsTr("This setup matches yours") : qsTr("Load this setup?")
    subtitle: !plan ? "" : Theme.tidy(
        plan.computer && plan.when ? qsTr("“%1”, saved on %2 on %3.").arg(plan.file).arg(plan.computer).arg(plan.when)
        : plan.when ? qsTr("“%1”, saved on %2.").arg(plan.file).arg(plan.when)
        : qsTr("“%1”.").arg(plan.file))
    maxWidth: 560

    Label {
        visible: sheet.nothing
        width: parent.width
        text: Theme.tidy(qsTr("Every setting in it is already the same here, and the same modules are on. Loading it would change nothing."))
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
                    Accessible.name: modelData.name + ", " + what.text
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
                        Label {
                            id: what
                            width: parent.width
                            role: "caption"
                            dim: true
                            tabular: true
                            text: {
                                var parts = []
                                if (r.modelData.changes > 0)
                                    parts.push(Store.plural(qsTr("%n setting(s) to change", "", r.modelData.changes), r.modelData.changes))
                                if (r.modelData.turn === "on") parts.push(qsTr("turns on"))
                                else if (r.modelData.turn === "off") parts.push(qsTr("turns off"))
                                return parts.join(" · ")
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
    // Commands Dash to Panel would run from its menus: said plainly, before anything is written.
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
            text: !sheet.plan ? "" : Theme.tidy(qsTr("It adds commands to Dash to Panel’s right-click menus: %1. They run when you pick them, so load a setup only if you know where it came from.")
                                                .arg(sheet.plan.commands.join(", ")))
        }
    }
    Label {
        visible: !sheet.nothing
        width: parent.width
        role: "caption"
        dim: true
        text: {
            if (!sheet.plan) return ""
            var s = qsTr("Settings the setup doesn’t change go back to Elite’s defaults. You can undo this right after.")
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
                var err = Store.loadSetup()
                sheet.loading = false
                sheet.close()
                sheet.loaded(err)
            }
        }
    ]
    onClosed: Store.cancelSetup()
}
