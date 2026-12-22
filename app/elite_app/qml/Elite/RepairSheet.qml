import QtQuick

// "Check and repair": what is broken in Elite, in words, with one button that fixes all of it. It
// looks when it opens; nothing changes until Fix is pressed, and GNOME still asks before it installs
// an extension. What Elite can't fix itself says what will: a new login, or a command to copy.
// Afterwards each fix says how it went.
Sheet {
    id: sheet
    objectName: "repairSheet"
    maxWidth: 580
    signal openUndo(string id, bool newest)
    readonly property string phase: Store.repairPhase
    readonly property bool done: phase === "done"
    readonly property var found: Store.findings
    readonly property var fixable: found.filter(function(f) { return f.action === "fix" })
    readonly property var failed: Store.repairResults.filter(function(r) { return !r.ok && !r.declined })
    readonly property bool needsLogin: Store.repairRelogin || found.some(function(f) { return f.action === "login" })
    // What the list shows: what is wrong, or how each fix went and then what is left for you.
    readonly property var lines: {
        if (phase === "checking") return []
        if (!done) return found
        var out = Store.repairResults.map(function(r) {
            return { module_id: r.module_id, title: r.message, detail: "", command: "", mark: r.ok ? "ok" : r.declined ? "declined" : "failed" }
        })
        var tried = {}
        Store.repairResults.forEach(function(r) { tried[r.key] = true })
        return out.concat(found.filter(function(f) { return !tried[f.key] }))
    }
    title: done ? (failed.length ? qsTr("Not everything could be fixed") : qsTr("Repair finished")) : qsTr("Check and repair")
    subtitle: phase === "checking" ? qsTr("Checking your modules…")
            : phase === "fixing" ? qsTr("Fixing. GNOME may ask you to confirm an install.")
            : Store.repairError !== "" ? Store.repairError
            : done ? (needsLogin ? qsTr("Log out and back in to finish.") : qsTr("Your modules are ready to use."))
            : found.length === 0 ? qsTr("Everything works. There’s nothing to fix.")
            : fixable.length === 0 ? qsTr("Elite found something it can’t fix by itself.")
            : Store.plural(qsTr("Elite found %1 thing(s) it can fix. Your settings stay as they are, unless a line says otherwise."), fixable.length)
                   .arg(Store.count(fixable.length))
    description: [subtitle].concat(lines.map(function(l) { return l.title + ". " + l.detail })).join(" ")
    onSubtitleChanged: if (visible && phase !== "checking") announce(subtitle)
    function announce(text) { if (contentItem) contentItem.Accessible.announce(text) }
    // The next step has the focus once Elite has looked, and again once it is done fixing.
    firstFocus: fixButton.visible && fixButton.enabled ? fixButton : loginButton.visible ? loginButton : closeButton
    onPhaseChanged: if (opened && phase !== "checking" && phase !== "fixing")
        Qt.callLater(function() { if (sheet.opened) sheet.firstFocus.forceActiveFocus(Qt.TabFocusReason) })
    onAboutToShow: if (phase === "") Store.checkHealth()
    onClosed: Store.closeRepair()

    Item {
        visible: sheet.phase === "checking"
        width: parent.width
        height: visible ? 72 : 0
        Spinner { anchors.centerIn: parent; size: 24; color: Theme.fgDim }
    }
    Card {
        objectName: "repairList"
        visible: sheet.lines.length > 0
        width: parent.width
        height: list.height
        Column {
            id: list
            width: parent.width
            Repeater {
                model: sheet.lines
                Item {
                    id: r
                    required property var modelData
                    required property int index
                    readonly property var mod: modelData.module_id ? Store.module(modelData.module_id) : null
                    readonly property string mark: modelData.mark || ""
                    readonly property bool working: sheet.phase === "fixing" && Store.repairStep === modelData.title
                    width: list.width
                    height: Math.max(56, texts.implicitHeight + 2 * Theme.s3)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: (mark === "ok" ? qsTr("Fixed: ") : mark === "failed" ? qsTr("Not fixed: ") : "") + modelData.title
                    Accessible.description: modelData.detail
                    ModuleIcon {
                        visible: r.mod !== null
                        x: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        module: r.mod
                        size: 28
                    }
                    Icon {
                        visible: r.mod === null
                        x: Theme.s4 + 4
                        anchors.verticalCenter: parent.verticalCenter
                        name: "puzzle"
                        size: 20
                        color: Theme.fgDim
                    }
                    Column {
                        id: texts
                        x: Theme.s4 + 28 + Theme.s3
                        width: parent.width - x - Theme.s4 - side.width - Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Label { text: r.modelData.title; width: parent.width; Accessible.ignored: true }
                        Label {
                            visible: text !== ""
                            width: parent.width
                            role: "caption"
                            dim: true
                            text: Theme.tidy(r.modelData.detail)
                            Accessible.ignored: true
                        }
                        Item { visible: cmd.visible || other.visible; width: 1; height: Theme.s1 }
                        CommandBox { id: cmd; visible: !!r.modelData.command && !other.visible; command: r.modelData.command || ""; maxWidth: texts.width }
                        Button {   // another version is the way out: the app can do that itself
                            id: other
                            objectName: "repairUndo-" + r.modelData.module_id
                            readonly property var u: Store.undoOf(r.modelData.module_id)
                            visible: /^elite undo /.test(r.modelData.command || "") && (u.recent === true || u.skipping === true)
                            text: u.skipping ? Store.useNewestText(r.modelData.module_id) : Store.goBackText(r.modelData.module_id)
                            Accessible.name: r.mod ? r.mod.name + ": " + text : text
                            onClicked: sheet.openUndo(r.modelData.module_id, u.skipping === true)
                        }
                    }
                    Item {   // how it went, or that it is being fixed now
                        id: side
                        width: 20
                        height: 20
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        Icon {
                            visible: r.mark !== "" && !r.working
                            anchors.centerIn: parent
                            name: r.mark === "ok" ? "circle-check" : r.mark === "failed" ? "circle-alert" : "minus"
                            size: 18
                            color: r.mark === "ok" ? Theme.success : r.mark === "failed" ? Theme.danger : Theme.fgDim
                        }
                        Loader {
                            anchors.centerIn: parent
                            active: r.working
                            sourceComponent: Spinner { size: 16; color: Theme.fgDim }
                        }
                    }
                    Rectangle {
                        visible: r.index < sheet.lines.length - 1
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

    footerLeft: [
        Button {
            objectName: "repairReport"
            kind: "plain"
            iconName: "copy"
            text: qsTr("Copy report")
            Accessible.description: qsTr("Versions and errors for a bug report, without your settings")
            onClicked: Store.copyRepairReport()
        }
    ]
    footer: [
        Button {
            visible: !sheet.done && sheet.phase === "" && sheet.fixable.length === 0
            text: qsTr("Check again")
            onClicked: Store.checkHealth()
        },
        Button {
            id: closeButton
            objectName: "repairClose"
            kind: sheet.fixable.length === 0 && !(sheet.done && sheet.needsLogin) ? "primary" : "secondary"
            text: sheet.done || sheet.fixable.length === 0 ? qsTr("Done") : qsTr("Not now")
            onClicked: sheet.close()
        },
        Button {
            id: loginButton
            visible: sheet.done && sheet.needsLogin
            kind: "primary"
            text: qsTr("Log out…")
            iconName: "log-out"
            onClicked: Store.logOut()
        },
        Button {
            id: fixButton
            objectName: "repairFix"
            visible: !sheet.done && sheet.fixable.length > 0
            kind: "primary"
            busy: sheet.phase === "fixing"
            enabled: sheet.phase !== "checking"
            text: busy ? qsTr("Fixing…") : sheet.fixable.length === 1 ? qsTr("Fix it") : qsTr("Fix all")
            onClicked: if (!busy) Store.repairAll()
        }
    ]
}
