import QtQuick

// Going back to the version a module had before its update, or on to the newest one again. It says what will
// happen before anything does; the system then asks for the password (a module that is a package), and the
// sheet says how it went. Closing the password dialog leads back to the question. If something else was
// installed in between, nothing is done and the question is asked anew.
Sheet {
    id: sheet
    objectName: "undoSheet"
    property string moduleId: ""
    property bool newest: false                 // on to the newest version again
    maxWidth: 480
    says: false                                 // onPhaseChanged does
    readonly property string name: (Store.module(moduleId) || ({ name: "" })).name
    readonly property var result: Store.undoResult.id === moduleId ? Store.undoResult : ({ title: "", text: "", note: "", detail: "" })
    readonly property string phase: result.id ? Store.undoPhase : ""
    readonly property bool asking: phase === "" || phase === "working"
    readonly property bool done: phase === "done"
    readonly property bool failed: phase === "failed"
    // The question as it was asked: once it is answered, the module has another version.
    property var u: ({})
    readonly property string target: (newest ? u.newer || u.skips : u.backTo) || ""
    title: !asking ? result.title
         : !newest ? (target ? qsTr("Go back to %1 %2?").arg(name).arg(target) : qsTr("Go back to the %1 from before?").arg(name))
         : u.newer ? qsTr("Use %1 %2?").arg(name).arg(target)
         : target ? qsTr("Use %1 %2 again?").arg(name).arg(target) : qsTr("Use the newer %1 again?").arg(name)
    subtitle: result.text                       // how it went, or why the question is asked anew
    readonly property string skips: !u.installed ? (u.skipping ? qsTr("Elite skips the version you have now too.") : qsTr("Elite skips the version you have now."))
                                  : u.skipping && u.skips ? qsTr("Elite skips %1 and %2.").arg(u.installed).arg(u.skips)
                                  : qsTr("Elite skips %1.").arg(u.installed)
    readonly property var steps: [
        ["sliders-horizontal", qsTr("Your settings stay as they are.")],
        newest ? ["arrow-down-to-line", Store.byItself(moduleId) ? qsTr("You get the newest version, and updates come by themselves again.")
                                                                 : qsTr("You get the newest version, and updates come with your system again.")]
               : ["package", skips + " " + Store.nextText(moduleId)]
    ].concat(u.password ? [["shield", qsTr("Your system asks for your password.")]] : [],
             Store.status(moduleId).on ? [["log-out", qsTr("Log out and back in to finish.")]] : [])
    // Where to find the way back, or on again: only where there is one.
    readonly property var next: Store.undoOf(moduleId)
    readonly property string after: !done ? "" : newest ? (next.recent ? qsTr("If it’s no better, you can go back again on the Updates page.") : "")
        : next.skipping ? qsTr("Elite skips the newer version until the next one is out. Changed your mind? The Updates page brings it back.") : ""
    description: [subtitle].concat(asking ? steps.map(function(s) { return s[1] }) : [after, result.note]).filter(Boolean).join(" ")
    firstFocus: asking ? goButton : failed && result.again ? retryButton : done && result.login ? logOutButton : closeButton
    // Once everything below says it as well.
    onPhaseChanged: if (opened) Qt.callLater(function() {
        if (!sheet.opened) return
        if (sheet.phase === "" && sheet.result.text) sheet.u = Store.undoOf(sheet.moduleId)
        if (sheet.phase !== "working" && sheet.result.text)
            sheet.contentItem.Accessible.announce((sheet.asking ? [sheet.subtitle, sheet.title] : [sheet.title + ".", sheet.description]).join(" "))
        sheet.firstFocus.forceActiveFocus(Qt.TabFocusReason)
    })
    onAboutToShow: { u = Store.undoOf(moduleId); Store.seeUndo(true) }
    onClosed: Store.seeUndo(false)
    function change() { Store.undoUpdate(moduleId, newest, u.now || "", u.target || "") }

    Card {
        objectName: "undoFacts"
        visible: sheet.asking
        width: parent.width
        height: list.height + 2 * Theme.s2
        Column {
            id: list
            y: Theme.s2
            width: parent.width
            Repeater {
                model: sheet.steps
                Item {
                    id: step
                    required property var modelData
                    width: list.width
                    height: words.implicitHeight + 2 * Theme.s2
                    Icon {
                        x: Theme.s4
                        y: Theme.s2 + Math.round((Theme.lineHeight(Theme.bodySize) - height) / 2)
                        name: step.modelData[0]
                        size: 18
                        color: Theme.fgDim
                    }
                    Label {
                        id: words
                        x: Theme.s4 + 18 + Theme.s3
                        y: Theme.s2
                        width: parent.width - x - Theme.s4
                        text: Theme.tidy(step.modelData[1])
                    }
                }
            }
        }
    }

    Label {
        objectName: "undoNote"
        visible: text !== ""
        width: parent.width
        dim: true
        text: Theme.tidy(sheet.after)
    }
    Label {   // something beside the change that didn't work
        objectName: "undoTrouble"
        visible: text !== ""
        width: parent.width
        text: Theme.tidy(sheet.result.note)
    }

    footerLeft: [
        Button {
            objectName: "undoDetails"
            visible: sheet.failed && !!sheet.result.detail
            kind: "plain"
            iconName: "copy"
            text: qsTr("Copy details")
            onClicked: { Store.copyText(sheet.result.detail); Store.note(qsTr("Copied the details"), null) }
        }
    ]
    footer: [
        Button {
            id: closeButton
            objectName: "undoClose"
            kind: sheet.firstFocus === this ? "primary" : "secondary"
            text: sheet.done ? (sheet.result.login ? qsTr("Later") : qsTr("Done")) : sheet.phase === "" ? qsTr("Cancel") : qsTr("Close")
            onClicked: sheet.close()
        },
        Button {
            id: goButton
            objectName: "undoGo"
            visible: sheet.asking
            kind: "primary"
            busy: sheet.phase === "working"
            text: busy ? (sheet.newest ? qsTr("Installing…") : qsTr("Going back…"))
                : sheet.target ? (sheet.newest ? qsTr("Use %1").arg(sheet.target) : qsTr("Go back to %1").arg(sheet.target))
                : sheet.newest ? qsTr("Use it again") : qsTr("Go back")
            onClicked: if (!busy) sheet.change()
        },
        Button {
            id: retryButton
            objectName: "undoRetry"
            visible: sheet.failed && sheet.result.again === true
            kind: "primary"
            text: qsTr("Try again")
            onClicked: sheet.change()
        },
        Button {
            id: logOutButton
            objectName: "undoLogOut"
            visible: sheet.done && sheet.result.login === true
            kind: "primary"
            text: qsTr("Log out…")
            iconName: "log-out"
            onClicked: Store.logOut()
        }
    ]
}
