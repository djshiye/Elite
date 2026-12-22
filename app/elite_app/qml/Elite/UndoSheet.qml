import QtQuick

// Going back to the version a module had before its update, or on to the newer one again. It says what will
// happen before anything does; the system then asks for the password (a module that is a package), and the
// sheet says how it went. Closing the password dialog leads back to the question.
Sheet {
    id: sheet
    objectName: "undoSheet"
    property string moduleId: ""
    property bool newest: false                 // on to the newer version again
    maxWidth: 480
    readonly property var mod: Store.module(moduleId) || ({ name: "" })
    readonly property string phase: Store.undoResult.id === moduleId ? Store.undoPhase : ""
    // The question as it was asked: once it is answered, the module has another version.
    property var u: ({})
    property string had: ""
    readonly property string target: newest ? u.skips || "" : u.backTo || ""
    title: phase === "done" ? (newest ? (target ? qsTr("%1 %2 is installed again").arg(mod.name).arg(target) : qsTr("%1 is installed again").arg(mod.name))
                                      : target ? qsTr("%1 is back to %2").arg(mod.name).arg(target) : qsTr("%1 is back to the version before").arg(mod.name))
         : phase === "failed" ? (newest ? qsTr("%1 couldn’t be updated").arg(mod.name) : qsTr("%1 couldn’t go back").arg(mod.name))
         : newest ? (target ? qsTr("Use %1 %2 again?").arg(mod.name).arg(target) : qsTr("Use the newer %1 again?").arg(mod.name))
         : target ? qsTr("Go back to %1 %2?").arg(mod.name).arg(target) : qsTr("Go back to the %1 from before?").arg(mod.name)
    subtitle: phase === "done" ? qsTr("Log out and back in to finish.")
            : phase === "failed" ? Store.undoResult.message : ""
    readonly property var facts: newest
        ? [["sliders-horizontal", qsTr("Your settings stay as they are.")],
           ["arrow-down-to-line", qsTr("Updates come by themselves again.")]]
        : [["sliders-horizontal", qsTr("Your settings stay as they are.")],
           ["package", had ? qsTr("Elite skips %1. The next version comes by itself.").arg(had)
                           : qsTr("Elite skips the version you have now. The next one comes by itself.")]]
    readonly property var steps: facts.concat(u.password ? [["shield", qsTr("Your system asks for your password.")]] : [],
                                              [["log-out", qsTr("Log out and back in to finish.")]])
    description: phase === "" || phase === "working" ? steps.map(function(s) { return s[1] }).join(" ") : subtitle
    firstFocus: phase === "done" ? logOutButton : phase === "failed" ? retryButton : goButton
    onPhaseChanged: {
        if (!opened) return
        if (phase === "done" || phase === "failed") contentItem.Accessible.announce(title + ". " + subtitle)
        if (phase !== "working") Qt.callLater(function() { if (sheet.opened) sheet.firstFocus.forceActiveFocus(Qt.TabFocusReason) })
    }
    onAboutToShow: { u = Store.undoOf(moduleId) || ({}); had = Store.installedVersion(Store.module(moduleId)) }
    onClosed: Store.closeUndo()

    Card {
        objectName: "undoFacts"
        visible: sheet.phase === "" || sheet.phase === "working"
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
        visible: sheet.phase === "done"
        width: parent.width
        dim: true
        text: Theme.tidy(sheet.newest ? qsTr("If it’s no better, you can go back again on the Updates page.")
                                      : qsTr("Elite skips the newer version until the next one is out. Changed your mind? The Updates page brings it back."))
    }

    footerLeft: [
        Button {
            objectName: "undoDetails"
            visible: sheet.phase === "failed" && !!Store.undoResult.detail
            kind: "plain"
            iconName: "copy"
            text: qsTr("Copy details")
            onClicked: { Store.copyText(Store.undoResult.detail); Store.note(qsTr("Copied the details"), null) }
        }
    ]
    footer: [
        Button {
            objectName: "undoClose"
            text: sheet.phase === "done" ? qsTr("Later") : sheet.phase === "" ? qsTr("Cancel") : qsTr("Close")
            onClicked: sheet.close()
        },
        Button {
            id: goButton
            objectName: "undoGo"
            visible: sheet.phase === "" || sheet.phase === "working"
            kind: "primary"
            busy: sheet.phase === "working"
            text: busy ? (sheet.newest ? qsTr("Installing…") : qsTr("Going back…"))
                : sheet.target ? (sheet.newest ? qsTr("Use %1").arg(sheet.target) : qsTr("Go back to %1").arg(sheet.target))
                : sheet.newest ? qsTr("Use it again") : qsTr("Go back")
            onClicked: if (!busy) Store.undoUpdate(sheet.moduleId, sheet.newest)
        },
        Button {
            id: retryButton
            objectName: "undoRetry"
            visible: sheet.phase === "failed"
            kind: "primary"
            text: qsTr("Try again")
            onClicked: Store.undoUpdate(sheet.moduleId, sheet.newest)
        },
        Button {
            id: logOutButton
            objectName: "undoLogOut"
            visible: sheet.phase === "done"
            kind: "primary"
            text: qsTr("Log out…")
            iconName: "log-out"
            onClicked: Store.logOut()
        }
    ]
}
