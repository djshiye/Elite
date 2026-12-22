import QtQuick

// "Keep your computers the same": pick a folder you already sync, say whose setup they share if another computer has one
// in it, and from then on see who follows, what came in last (with Undo) and what waits for your yes. What it shows is
// Store.sameSetup (bridge/samewords.py); nothing here changes a setting before you say so.
Sheet {
    id: sheet
    objectName: "sameSetupSheet"
    readonly property var s: Store.sameSetup
    readonly property string mode: s.mode                 // "off", "asking" or "on"
    readonly property bool wiped: s.why === "wiped"       // the settings here are gone
    readonly property bool met: s.why === "met"           // another computer turned out to have started in the folder too
    readonly property bool missing: mode === "on" && s.missing
    readonly property var plan: mode === "asking" ? s.plan : ({ modules: [], changes: 0, commands: 0 })
    readonly property bool matches: plan.modules.length === 0
    readonly property string others: s.names !== "" ? s.names : qsTr("your other computers")
    property bool showModules: false
    // The question can come up by itself while the sheet is open, right where "Done" was. A press that was meant for that
    // never answers it, and the focus is on the button that changes nothing.
    readonly property string question: mode === "asking" ? s.why + "/" + others : ""
    property bool byItself: false
    onQuestionChanged: if (question !== "") {
        justAsked.restart()
        byItself = opened && s.why !== ""
    }
    Timer { id: justAsked; objectName: "sameJustAsked"; interval: 700 }
    // You chose, and the sheet closed: a problem then comes as a toast.
    property bool underWay: false
    maxWidth: met ? 700 : 580                            // one more button

    title: mode === "off" ? qsTr("Keep your computers the same")
         : missing ? qsTr("Elite can’t find the shared folder")
         : mode === "on" ? (s.names === "" && s.waiting !== "" ? qsTr("Waiting for %1").arg(s.waiting) : qsTr("Your computers are kept the same"))
         : wiped ? qsTr("Your settings here are gone") : qsTr("Whose setup should they share?")
    subtitle: Theme.tidy(
          mode === "off" ? qsTr("Change a setting on one computer and the others follow, through a folder you already sync. Elite uses no server of its own.")
        : missing ? qsTr("It goes on as soon as the folder is back. To use another folder, stop here first, then pick the new one.")
        : mode === "on" ? qsTr("Change a setting on one and the others follow. A module you switch on or off here is on or off there too.")
        : wiped ? qsTr("They went back to the defaults, and not by anything you did in Elite. Nothing was changed on %1.").arg(others)
        : met ? qsTr("There’s a setup from %1 in the shared folder too. It got here after this computer had started.").arg(others)
        : qsTr("This folder already has the setup of %1.").arg(others))
    description: [subtitle, s.error].concat(mode === "asking" ? [planIntro.text].concat(plan.modules.map(function(m) {
        return m.name + ": " + Store.changeLines(m).join(", ") + "." })) : []).filter(Boolean).join(" ")
    firstFocus: mode === "asking" ? (byItself ? closeButton : theirsButton) : mode === "on" ? doneButton : s.suggestions.length ? null : pickButton
    onAboutToShow: { showModules = byItself = false; Store.sameSuggest() }
    onClosed: if (mode === "asking" && s.why === "" && !underWay) Store.sameCancel()
    // The next step has the focus when what you picked leads to another one.
    onModeChanged: if (opened) Qt.callLater(function() {
        if (!sheet.opened) return
        sheet.contentItem.Accessible.announce(sheet.title + ". " + sheet.subtitle)
        sheet.focusFirst()
    })
    onSChanged: {
        if (underWay && !s.busy) {
            underWay = false
            if (s.error !== "") Store.problem(s.error)
        }
        Qt.callLater(keepFocus)
    }
    // Everything here is drawn from Store.sameSetup, which is a new object after each change. The lists below count
    // their rows, so a row stays (and the focus on it); where what had the focus is gone, the focus starts again.
    function keepFocus() {
        var f = opened && host ? host.Window.activeFocusItem : null
        if (opened && (!f || !f.visible || f === contentItem || !isInside(f, contentItem))) focusFirst()
    }
    function choose(keep) {
        if (s.busy || justAsked.running) return
        underWay = true
        Store.sameStart(keep)
        close()
    }

    component Note: Item {          // a line of its own with a sign in front
        property string text
        property string sign: "info"
        property color tint: Theme.fgDim
        visible: text !== ""
        width: parent.width
        height: visible ? Math.max(noteSign.height, noteText.height) : 0
        Icon { id: noteSign; name: parent.sign; size: 18; color: parent.tint; y: 1 }
        Label {
            id: noteText
            anchors.left: noteSign.right
            anchors.leftMargin: Theme.s2
            anchors.right: parent.right
            text: Theme.tidy(parent.text)
        }
    }
    component Hint: Label { width: parent.width; role: "caption"; dim: true; visible: text !== "" }
    component Divider: Rectangle {
        property real inset: Theme.s4
        anchors.bottom: parent.bottom
        x: inset
        width: parent.width - x
        height: Theme.hairline
        color: Theme.divider
    }

    Note { objectName: "sameError"; text: sheet.s.error; sign: "circle-alert"; tint: Theme.danger }

    // ---- picking the folder ------------------------------------------------------------------------
    Card {
        objectName: "sameSuggestions"
        visible: sheet.mode === "off" && sheet.s.suggestions.length > 0
        width: parent.width
        height: offers.height
        Column {
            id: offers
            width: parent.width
            Repeater {
                model: sheet.mode === "off" ? sheet.s.suggestions.length : 0
                ActionRow {
                    required property int index
                    readonly property var place: sheet.s.suggestions[index] || ({ name: "", path: "", shown: "" })
                    objectName: "sameUse-" + index
                    title: place.name
                    subtitle: place.shown
                    iconName: "folder-open"
                    last: index === sheet.s.suggestions.length - 1
                    enabled: !sheet.s.busy
                    Accessible.name: qsTr("Use %1").arg(title)
                    onClicked: Store.sameUse(place.path)
                }
            }
        }
    }
    Hint {
        visible: sheet.mode === "off"
        text: Theme.tidy((sheet.s.suggestions.length ? "" : qsTr("Any folder works that a sync app keeps on all your computers: Nextcloud, Dropbox, Syncthing or another one.") + " ")
                         + qsTr("Elite makes a folder named Elite in it, with one small file for each computer. The files hold your Elite settings and nothing else."))
    }

    // ---- whose setup -------------------------------------------------------------------------------
    Label {
        id: planIntro
        visible: sheet.mode === "asking"
        width: parent.width
        text: Theme.tidy(sheet.matches ? qsTr("This computer already matches it, so nothing changes here.")
                       : sheet.wiped ? qsTr("Bringing them back changes this here:")
                       : sheet.met ? qsTr("With the other one, this changes here:")
                       : qsTr("With the shared setup, this changes here:"))
    }
    ChangesCard { objectName: "samePlan"; modules: sheet.plan.modules }
    Hint {
        visible: sheet.mode === "asking"
        text: {
            if (!visible) return ""
            var out = []
            if (sheet.plan.commands > 0)
                out.push(Store.plural(qsTr("%n more setting(s) would add commands, so Elite asks you about them first.", "", sheet.plan.commands), sheet.plan.commands))
            if (sheet.wiped) out.push(qsTr("If you start over with the defaults instead, %1 will follow.").arg(sheet.others))
            else out.push(qsTr("You can undo this right after. If you keep this computer’s setup instead, %1 will follow it.").arg(sheet.others))
            return Theme.tidy(out.join(" "))
        }
    }

    // ---- while it is on ----------------------------------------------------------------------------
    Repeater {       // new entries that would run commands: said first, and never used before you say yes
        model: sheet.mode === "on" ? sheet.s.held.length : 0
        Card {
            id: held
            required property int index
            readonly property var it: sheet.s.held[index] || ({ id: "", name: "", no: false, commands: [], ask: [], from: "" })
            // A yes is for what you read: not in the moment something else took its place.
            readonly property string says: it.commands.join("\n")
            onSaysChanged: justChanged.restart()
            Timer { id: justChanged; interval: 700 }
            objectName: "sameHeld-" + index
            width: parent.width
            height: heldCol.height + 2 * Theme.s4
            Accessible.role: Accessible.Grouping
            Accessible.name: heldTitle.text + " " + it.commands.join("; ")
            ModuleIcon { id: heldIcon; x: Theme.s4; y: Theme.s4; module: Store.module(held.it.id); size: 28 }
            Column {
                id: heldCol
                anchors.left: heldIcon.right
                anchors.leftMargin: Theme.s3
                anchors.right: parent.right
                anchors.rightMargin: Theme.s4
                y: Theme.s4
                spacing: Theme.s1
                Label {
                    id: heldTitle
                    width: parent.width
                    text: Theme.tidy((held.it.no ? qsTr("You left out these entries for %1 from %2. They run commands when you pick them:")
                                                        : qsTr("%1 got new entries on %2 that run commands when you pick them:"))
                                     .arg(held.it.name).arg(held.it.from))
                    Accessible.ignored: true
                }
                Repeater {
                    model: held.it.commands
                    Text {
                        required property string modelData
                        width: heldCol.width
                        text: modelData
                        textFormat: Text.PlainText       // from a file: never markup, which could hide part of it
                        wrapMode: Text.WrapAnywhere
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.captionSize
                        color: Theme.fg
                        Accessible.ignored: true
                    }
                }
                Item { width: 1; height: Theme.s1 }
                Flow {
                    width: parent.width
                    spacing: Theme.s2
                    Button {
                        objectName: "sameYes-" + held.index
                        text: qsTr("Use them here too")
                        Accessible.name: qsTr("Use the new entries for %1 here too").arg(held.it.name)
                        onClicked: if (!justChanged.running) Store.sameAnswer(held.it.ask, true)
                    }
                    Button {
                        objectName: "sameNo-" + held.index
                        visible: !held.it.no
                        kind: "plain"
                        text: qsTr("Not on this computer")
                        Accessible.name: qsTr("Leave the new entries for %1 out on this computer").arg(held.it.name)
                        onClicked: Store.sameAnswer(held.it.ask, false)
                    }
                }
            }
        }
    }
    Card {
        objectName: "sameComputers"
        visible: sheet.mode === "on" && !sheet.missing
        width: parent.width
        height: computers.height
        Column {
            id: computers
            width: parent.width
            Repeater {
                model: sheet.mode === "on" ? sheet.s.computers.length : 0
                Item {
                    id: pc
                    required property int index
                    readonly property var it: sheet.s.computers[index] || ({ id: "", name: "", when: "", waits: false })
                    width: computers.width
                    height: Math.max(56, pcText.height + 2 * Theme.s3)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: it.name + ". " + pcWhen.text
                    Icon { id: pcIcon; x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; name: "monitor"; size: 20; color: Theme.fgDim }
                    Column {
                        id: pcText
                        anchors.left: pcIcon.right
                        anchors.leftMargin: Theme.s3
                        anchors.right: pcRemove.left
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Label { width: parent.width; text: pc.it.name; Accessible.ignored: true }
                        Label {
                            id: pcWhen
                            width: parent.width
                            role: "caption"
                            dim: true
                            tabular: true
                            text: pc.it.waits ? qsTr("Waits for you: open Elite there and say whose setup they share")
                                : pc.it.when !== "" ? qsTr("Last sent something %1").arg(pc.it.when) : qsTr("Hasn’t sent anything yet")
                            Accessible.ignored: true
                        }
                    }
                    IconButton {
                        id: pcRemove
                        objectName: "sameRemove-" + pc.index
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        width: 32; height: 32
                        iconName: "x"
                        iconSize: 16
                        text: qsTr("Remove %1").arg(pc.it.name)
                        tip: qsTr("Remove a computer you no longer use")
                        onClicked: Store.sameForget(pc.it.id)
                    }
                    Divider { visible: pc.index < sheet.s.computers.length - 1; inset: Theme.s4 + 20 + Theme.s3 }
                }
            }
            Item {               // the first one: what to do on the others
                visible: sheet.s.computers.length === 0
                width: parent.width
                height: visible ? nextText.height + 2 * Theme.s4 : 0
                Icon { id: nextIcon; x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; name: "monitor"; size: 20; color: Theme.fgDim }
                Column {
                    id: nextText
                    anchors.left: nextIcon.right
                    anchors.leftMargin: Theme.s3
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.s4
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Label { width: parent.width; text: qsTr("Ready for your other computers") }
                    Label {
                        width: parent.width
                        role: "caption"
                        dim: true
                        text: Theme.tidy(qsTr("Open this in Elite there, from the main menu, and pick the same folder."))
                    }
                }
            }
        }
    }
    Card {
        objectName: "sameLast"
        visible: sheet.mode === "on" && !sheet.missing && sheet.s.last.title !== undefined
        width: parent.width
        height: visible ? Math.max(56, lastText.height + 2 * Theme.s3) : 0
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Last change: %1").arg(lastTitle.text)
        Icon { id: lastIcon; x: Theme.s4; anchors.verticalCenter: parent.verticalCenter; name: "arrow-down-to-line"; size: 20; color: Theme.fgDim }
        Column {
            id: lastText
            anchors.left: lastIcon.right
            anchors.leftMargin: Theme.s3
            anchors.right: lastUndo.left
            anchors.rightMargin: Theme.s3
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Label { id: lastTitle; width: parent.width; text: sheet.s.last.title || ""; Accessible.ignored: true }
            Label {
                width: parent.width
                role: "caption"
                dim: true
                tabular: true
                text: {
                    var last = sheet.s.last, when = Store.capitalized(last.when || "")
                    return last.names && last.names.length ? when + " · " + Store.joinNames(last.names, 4) : when
                }
            }
        }
        Button {
            id: lastUndo
            objectName: "sameUndo"
            anchors.right: parent.right
            anchors.rightMargin: Theme.s4
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Undo")
            iconName: "undo-2"
            Accessible.name: qsTr("Undo the last change, on every computer")
            onClicked: Store.sameUndo()
        }
    }
    Card {
        id: which
        objectName: "sameModules"
        readonly property var list: sheet.mode === "on" && !sheet.missing ? sheet.s.modules : []
        readonly property var apart: list.filter(function(m) { return !m.same })
        visible: list.length > 0
        width: parent.width
        height: whichCol.height
        Column {
            id: whichCol
            width: parent.width
            ActionRow {
                objectName: "sameShowModules"
                iconName: "layers-2"
                title: which.apart.length === 0 ? qsTr("All modules are kept the same")
                     : which.apart.length === which.list.length ? qsTr("No module is kept the same")
                     : qsTr("All but %1 are kept the same").arg(Store.joinNames(which.apart.map(function(m) { return m.name }), 3))
                trailingIcon: sheet.showModules ? "chevron-up" : "chevron-down"
                Accessible.description: sheet.showModules ? qsTr("Hide the modules") : qsTr("Choose which modules")
                onClicked: sheet.showModules = !sheet.showModules
            }
            Repeater {
                model: sheet.showModules ? which.list.length : 0
                Item {
                    id: mr
                    required property int index
                    readonly property var it: which.list[index] || ({ id: "", name: "", same: true })
                    width: whichCol.width
                    height: Math.max(48, mrName.height + 2 * Theme.s2)
                    Divider { anchors.bottom: undefined; anchors.top: parent.top }
                    ModuleIcon { id: mrIcon; x: Theme.s4 - 1; anchors.verticalCenter: parent.verticalCenter; module: Store.module(mr.it.id); size: 22 }
                    Label {
                        id: mrName
                        anchors.left: mrIcon.right
                        anchors.leftMargin: Theme.s3 - 1
                        anchors.right: mrSwitch.left
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        text: mr.it.name
                        Accessible.ignored: true
                    }
                    Switch {
                        id: mrSwitch
                        objectName: "sameModule-" + mr.it.id
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        checked: mr.it.same
                        accessibleName: qsTr("Keep %1 the same on every computer").arg(mr.it.name)
                        onToggled: Store.sameModule(mr.it.id, checked)
                    }
                }
            }
        }
    }
    Hint { text: sheet.mode === "on" && sheet.showModules ? Theme.tidy(qsTr("One that you turn back on here gets the settings your other computers have.")) : "" }
    Repeater {
        model: sheet.mode !== "off" ? sheet.s.notes : []
        Note { required property string modelData; text: modelData }
    }
    Hint {
        objectName: "sameFolder"
        visible: sheet.mode !== "off"
        text: qsTr("The folder is %1").arg(sheet.s.folder)
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
    }

    footerLeft: [
        Button {
            objectName: "sameStop"
            visible: sheet.mode === "on" || sheet.met
            kind: "plain"
            text: qsTr("Stop on this computer")
            Accessible.description: qsTr("Its settings stay as they are, and the others go on without it")
            onClicked: Store.sameStop()
        }
    ]
    footer: [
        Button {
            id: closeButton
            objectName: "sameClose"
            visible: sheet.mode !== "on"
            text: sheet.s.why !== "" ? qsTr("Not now") : qsTr("Cancel")
            onClicked: sheet.close()
        },
        Button {
            id: pickButton
            objectName: "samePick"
            visible: sheet.mode === "off"
            kind: sheet.s.suggestions.length ? "secondary" : "primary"
            busy: sheet.s.busy
            text: sheet.s.suggestions.length ? qsTr("Choose another folder…") : qsTr("Choose a folder…")
            onClicked: if (!busy) Store.samePick()
        },
        Button {
            objectName: "sameMine"
            visible: sheet.mode === "asking"
            text: sheet.wiped ? qsTr("Start over everywhere") : qsTr("Use this computer’s")
            Accessible.name: sheet.wiped ? qsTr("Start over with the defaults on every computer") : qsTr("Use this computer’s setup on every computer")
            onClicked: sheet.choose("mine")
        },
        Button {
            id: theirsButton
            objectName: "sameTheirs"
            visible: sheet.mode === "asking"
            kind: "primary"
            text: sheet.wiped ? qsTr("Bring them back") : sheet.met ? qsTr("Use the other one") : qsTr("Use the shared one")
            Accessible.name: sheet.wiped ? qsTr("Bring your settings back") : sheet.met ? qsTr("Use the other setup here") : qsTr("Use the shared setup here")
            onClicked: sheet.choose("theirs")
        },
        Button {
            id: doneButton
            objectName: "sameDone"
            visible: sheet.mode === "on"
            kind: "primary"
            text: qsTr("Done")
            onClicked: sheet.close()
        }
    ]
}
