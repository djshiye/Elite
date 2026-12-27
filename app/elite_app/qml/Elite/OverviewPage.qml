import QtQuick
import QtQuick.Templates as T

// Overview: what needs you first, then a true-scale map of your desktop, then the settings you
// changed. One sentence under the title says how things are. The sidebar is the map's legend;
// when the sidebar is hidden (a narrow window) or the map gives way, the list of modules shows.
Page {
    id: ov
    title: qsTr("Overview")
    subtitle: sentence()
    // The same tone as the cards below: red only for a module that stopped working, else a warning.
    readonly property bool anyError: { rev; return Store.needsYou().some(function(mid) { return Store.status(mid).state === "error" }) }
    subtitleIcon: { rev; return Store.modules.length === 0 ? "triangle-alert"
                         : Store.needsYou().length ? (ov.anyError ? "circle-alert" : "triangle-alert")
                         : ov.showRepair || ov.showWait ? "triangle-alert"
                         : Store.checking ? ""
                         : (Store.update.update_available === true ? "arrow-down-to-line" : "circle-check") }
    subtitleColor: { rev; return Store.modules.length === 0 ? Theme.warning
                          : Store.needsYou().length ? (ov.anyError ? Theme.danger : Theme.warning)
                          : ov.showRepair || ov.showWait ? Theme.warning
                          : (Store.update.update_available === true ? Theme.accentText : Theme.success) }
    property string hoverModule: ""
    property url wallpaper: ""
    property url wallpaperBlur: ""
    property string pictureOptions: "zoom"
    property color primaryColor: "#023c88"
    property color secondaryColor: "#5789ca"
    property string shadingType: "solid"
    property size screenSize: Qt.size(1920, 1080)
    property string buttonLayout: "appmenu:close"
    property bool legendInSidebar: true          // the sidebar is on screen, so it is the map's legend
    property url appIcon: "../assets/io.github.djshiye.Elite.svg"
    signal hovered(string id)
    signal openTakeover()
    signal openRepair(Item from, bool byKeys)
    signal openSame(Item from, bool byKeys)
    signal openWhatsNew(Item from, bool byKeys)
    signal openUndo(string id, Item from, bool byKeys)      // go back to the version before a module's update
    signal resetSetting(string mid, string key)
    signal loadSetup(Item from, bool byKeys)      // App opens the file chooser, then the sheet
    readonly property int rev: Store.revision
    readonly property bool showMap: room >= 600     // the brief: at 640 px the map gives way to the list
    // Two columns need room for both at the text size in use: at 1.6x text and up, one column.
    readonly property bool sideBySide: room >= 760 * Math.max(1, 0.8 * Theme.textScale)
    // The map leads the page: as large as the window lets it be while the whole of it stays in view.
    // Everything here comes from the page's own size, never from the column's, which follows it.
    readonly property real room: width - 2 * sidePadding
    readonly property real listMin: Math.round(300 * Math.max(1, Theme.textScale))
    readonly property real listMax: Math.round(420 * Math.max(1, Theme.textScale))
    readonly property real screenShape: Math.max(400, screenSize.height) / Math.max(640, screenSize.width)
    // Under the page's title and above its bottom edge, less the map's own caption bar.
    readonly property real mapRoomH: height - Math.round(88 * Math.max(1, Theme.textScale)) - map.barH - Theme.s4 - Theme.s8
    readonly property real mapFitW: Math.max(720, Math.round(mapRoomH / screenShape))
    // The changes go beside the map where it keeps most of the size it could have; else under it.
    readonly property bool changesBeside: showMap && legendInSidebar && sideBySide
                                          && Math.min(mapFitW, room - Theme.s6 - listMin) >= 0.76 * Math.min(mapFitW, room)
    maxColumnWidth: changesBeside ? mapFitW + Theme.s6 + listMax : mapFitW
    // What the attention area shows, as plain conditions. (A card's own `visible` reads false while its
    // column is hidden, so the column must not be shown or hidden from its children's `visible`.)
    readonly property bool showWait: { rev; return (Store.update.warning || "") !== "" }
    readonly property bool showUpdate: { rev; return Store.update.update_available === true && Store.updatePhase !== "installed" }
    // Turned on: the card stays, saying so, until Done.
    readonly property bool showLoginGlass: { rev; return Store.loginGlass !== null }
    readonly property bool loginGlassOn: Store.loginGlassPhase === "on"
    readonly property bool showRepair: { rev; return Store.gatherFixes() }
    // The modules with a card of their own: not the ones the repair card already covers.
    function ownCards() {
        if (!Store.gatherFixes()) return Store.needsYou()
        var there = Store.fixes().map(function(f) { return f.module_id })
        return Store.needsYou().filter(function(id) { return there.indexOf(id) < 0 || Store.status(id).state === "error" })
    }
    readonly property bool noModules: Store.modules.length === 0
    // The same setup on every computer: only what waits for your answer is said up here.
    readonly property var held: Store.sameSetup.held.filter(function(h) { return !h.no })
    readonly property bool showSame: Store.sameSetup.why !== "" || held.length > 0
    readonly property bool showTakeover: { rev; return Store.takeover.length > 0 && !Store.takeoverSeen }

    // A card that closes itself (No thanks, Done, Got it): focus goes to the first button of
    // the card that takes its place, else the one above, else the page title, and the result is
    // said aloud. byKeys: the button was pressed from the keyboard, so the focus ring shows.
    // work: the Store call that closes the card; if it returns a sentence (which Store shows and
    // says), the card stays and focus stays on it.
    function closingCard(card, message, byKeys, work) {
        var before = visibleCards(), i = Math.max(0, before.indexOf(card))
        var err = work ? (work() || "") : ""     // Store says the sentence itself
        Qt.callLater(function() {
            var now = visibleCards(), target = null
            if (now.length) target = now[Math.min(i, now.length - 1)].firstAction()
            if (target) target.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
            else ov.focusTitle(byKeys)
            if (!err) ov.Accessible.announce(message)
        })
    }
    // One accent-filled button per screen at most: the main action of the first card, the most
    // urgent one, unless it logs you out. Every other card's main action is a plain filled button,
    // so nothing outranks the card above it.
    function leadsWith(card) {
        rev; problems.count; ov.noModules; ov.showUpdate; ov.showLoginGlass; ov.showTakeover; ov.showRepair; ov.showSame
        if (ov.noModules || ov.showRepair || problems.count > 0) return false
        if (ov.showSame) return card === sameCard
        if (card === updateCard) return ov.showUpdate
        if (card === glassCard) return ov.showLoginGlass && !ov.showUpdate
        return false
    }
    function visibleCards() {
        var out = []
        for (var i = 0; i < attention.children.length; i++) {
            var c = attention.children[i]
            if (c.visible && c.firstAction !== undefined) out.push(c)
        }
        return out
    }
    function sentence() {
        rev
        if (Store.modules.length === 0) return qsTr("No Elite modules were found.")
        var bad = Store.needsYou(), off = Store.offModules(), out = []
        var broken = bad.filter(function(id) { return Store.status(id).state !== "needs-relogin" })
        var relog = bad.filter(function(id) { return Store.status(id).state === "needs-relogin" })
        if (broken.length) out.push(broken.length === 1 ? qsTr("%1 needs attention.").arg(Store.names(broken))
                                                         : qsTr("%1 need attention.").arg(Store.capitalized(Store.namesOrCount(broken))))
        // Something no module's own state says (a clash, a skipped login step).
        if (!broken.length && ov.showRepair) {
            var fixes = Store.fixes().length
            out.push(fixes === 1 ? qsTr("One thing needs fixing.") : qsTr("%1 things need fixing.").arg(Store.capitalized(Store.count(fixes))))
        }
        if (Store.update.update_available === true && Store.updatePhase !== "installed")
            out.push(Store.update.message || qsTr("Updates are available."))
        if (ov.showWait) out.push(qsTr("Wait with your next system update."))
        if (Store.checking) out.push(qsTr("Checking your modules…"))
        if (relog.length) out.push(qsTr("Log out to finish loading %1.").arg(Store.namesOrCount(relog)))
        if (!out.length) {
            if (!off.length) return qsTr("All %1 modules are on and working.").arg(Store.count(Store.modules.length))
            return off.length === 1 ? qsTr("%1 is off. Everything else is on and working.").arg(Store.names(off))
                                    : qsTr("%1 are off. Everything else is on and working.").arg(Store.names(off))
        }
        return out.join(" ")
    }

    // ---- first run ----------------------------------------------------------------------------
    // On a wide window the welcome sits beside the map it explains, where "Your changes" will be
    // (there are none yet), so the whole map is in the first screen; otherwise it leads the page.
    readonly property bool welcomeBeside: Store.firstRun && duo.beside
    function dismissWelcome(byKeys) {
        if (!ov.welcomeBeside) {
            ov.closingCard(null, qsTr("Welcome hidden"), byKeys, function() { return Store.dismissWelcome() })
            return
        }
        var err = Store.dismissWelcome() || ""
        if (err) return                                   // Store says why; the card and focus stay
        Qt.callLater(function() {
            changes.focusTitle(byKeys)
            ov.Accessible.announce(qsTr("Welcome hidden"))
        })
    }
    component WelcomeCard: Card {
        id: wc
        property bool side: false
        height: wcBody.implicitHeight + 2 * Theme.s5
        Item {
            id: wcBody
            x: Theme.s5
            y: Theme.s5
            width: parent.width - 2 * Theme.s5
            implicitHeight: wc.side ? wcText.y + wcText.implicitHeight : Math.max(56, wcText.implicitHeight)
            Image {
                id: wcIcon
                width: wc.side ? 40 : 56; height: width
                source: ov.appIcon
                sourceSize: Qt.size(112, 112)
                smooth: true
            }
            Label {
                id: wcTitleSide
                visible: wc.side
                anchors.left: wcIcon.right
                anchors.leftMargin: Theme.s3
                anchors.right: parent.right
                anchors.verticalCenter: wcIcon.verticalCenter
                text: qsTr("Elite is set up")
                role: "headline"
                Accessible.role: Accessible.Heading
            }
            Column {
                id: wcText
                x: wc.side ? 0 : wcIcon.width + Theme.s4
                y: wc.side ? wcIcon.height + Theme.s3 : 0
                width: parent.width - x
                spacing: Theme.s1
                Label { visible: !wc.side; text: qsTr("Elite is set up"); role: "headline"; width: parent.width; Accessible.role: Accessible.Heading }
                Label {
                    width: parent.width
                    dim: true
                    text: Theme.tidy(qsTr("The map shows what each module does on your desktop. To change one, pick it on the left or search for any setting."))
                }
                Item { width: 1; height: Theme.s2 }
                Button {
                    objectName: wc.side ? "welcomeGotItSide" : "welcomeGotIt"
                    text: qsTr("Got it")
                    Accessible.name: qsTr("Got it, hide the welcome")
                    onClicked: ov.dismissWelcome(visualFocus)
                }
            }
        }
    }
    WelcomeCard {
        id: welcome
        visible: Store.firstRun && !ov.welcomeBeside
        width: parent.width
    }

    // ---- needs you ----------------------------------------------------------------------------
    Column {
        id: attention
        width: parent.width
        spacing: Theme.s3
        visible: ov.noModules || ov.showRepair || problems.count > 0 || ov.showSame || ov.showWait || ov.showUpdate || ov.showLoginGlass || ov.showTakeover
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Needs you")

        AttentionCard {
            objectName: "noModulesCard"
            visible: ov.noModules
            tone: "warning"
            title: qsTr("No Elite modules were found")
            body: qsTr("Try installing Elite again. That brings the modules back.")
        }

        // Several things Elite can fix, or one that no module's card says: one card, one button.
        AttentionCard {
            id: repairCard
            objectName: "repairCard"
            visible: ov.showRepair
            readonly property var fixes: { ov.rev; return Store.fixes() }
            tone: "warning"
            title: fixes.length === 1 ? fixes[0].title
                 : qsTr("%1 things need fixing").arg(Store.capitalized(Store.count(fixes.length)))
            body: fixes.length === 1 ? fixes[0].detail
                : Theme.tidy(Store.joinNames(fixes.map(function(f) { return f.title }), 3) + ".")
            Button {
                objectName: "repairOpen"
                kind: "primary"
                text: repairCard.fixes.length === 1 ? qsTr("Fix it…") : qsTr("Fix them…")
                onClicked: ov.openRepair(this, visualFocus)
            }
        }

        // One card for each thing that is wrong, whether one module has it or ten.
        Repeater {
            id: problems
            model: { ov.rev; return Store.gathered(ov.ownCards()).map(function(g) { return g.cause + ":" + g.ids.join(",") }) }
            AttentionCard {
                id: pc
                objectName: many ? "problems-" + cause : "problem-" + ids[0]
                required property string modelData
                required property int index
                readonly property string cause: modelData.split(":")[0]
                readonly property var ids: modelData.split(":")[1].split(",")
                readonly property bool many: ids.length > 1
                readonly property string number: Store.count(ids.length)
                readonly property var st: Store.status(ids[0])
                readonly property var m: Store.module(ids[0])
                readonly property string name: m ? m.name : ""
                readonly property string names: Store.names(ids)
                readonly property bool stopped: cause === "error"
                readonly property bool installing: ids.some(function(id) { return Store.status(id).installing === true })
                readonly property bool undoable: !many && (st.state === "error" || st.state === "outdated") && Store.undoOf(ids[0]).recent === true
                readonly property bool leads: index === 0 && !ov.showRepair
                module: many ? null : m
                tone: stopped ? "danger" : "warning"
                iconName: stopped ? "circle-alert" : cause === "needs-relogin" ? "log-out" : "triangle-alert"
                title: many ? (stopped ? qsTr("%1 modules stopped working").arg(Store.capitalized(number))
                             : cause === "install" ? qsTr("%1 modules aren’t installed yet").arg(Store.capitalized(number))
                             : cause === "missing" ? qsTr("%1 modules aren’t installed").arg(Store.capitalized(number))
                             : cause === "unreadable" ? qsTr("The settings of %1 modules aren’t available").arg(number)
                             : cause === "unknown" ? qsTr("Elite can’t tell how %1 modules are doing").arg(number)
                             : cause === "needs-relogin" ? qsTr("Log out to finish loading %1 modules").arg(number)
                             : cause === "waits-for-author" ? qsTr("%1 modules wait for an update from their authors").arg(Store.capitalized(number))
                             : qsTr("%1 modules need an update").arg(Store.capitalized(number)))
                     : stopped ? qsTr("%1 stopped working").arg(name)
                     : cause === "install" ? qsTr("%1 isn’t installed yet").arg(name)
                     : cause === "missing" ? qsTr("%1 isn’t installed").arg(name)
                     : cause === "unreadable" ? qsTr("%1’s settings aren’t available").arg(name)
                     : cause === "unknown" ? qsTr("Elite can’t tell how %1 is doing").arg(name)
                     : cause === "needs-relogin" ? qsTr("Log out to finish loading %1").arg(name)
                     : qsTr("%1 needs an update").arg(name)
                body: many ? (stopped ? qsTr("%1 ran into an error. GNOME starts them again when you log in. If it keeps happening, copy the errors into a bug report.").arg(names)
                            : cause === "install" ? qsTr("Elite installs %1 from extensions.gnome.org with your Elite settings. GNOME asks you to confirm.").arg(names)
                            : cause === "missing" ? qsTr("The files of %1 are missing. Check and repair says how to bring them back.").arg(names)
                            : cause === "unreadable" ? qsTr("Elite couldn’t read the settings of %1. They keep running as they are.").arg(names)
                            : cause === "unknown" ? sameDetail()
                            : cause === "needs-relogin" ? qsTr("GNOME finishes loading %1 the next time you log in.").arg(names)
                            : cause === "waits-for-author" ? qsTr("%1 don’t support GNOME %2 yet. Their authors have to release versions that do. GNOME then installs them by itself.").arg(names).arg(Store.gnomeVersion)
                            : qsTr("%1 don’t support GNOME %2 yet. Updates bring versions that do.").arg(names).arg(Store.gnomeVersion))
                    : stopped && undoable ? Store.brokenText(ids[0])
                    : stopped ? qsTr("It ran into an error. GNOME starts it again when you log in. If it keeps happening, copy the error into a bug report.")
                    : cause === "install" ? qsTr("Elite installs it from extensions.gnome.org with your Elite settings. GNOME asks you to confirm.")
                    : cause === "missing" ? qsTr("Its files are missing. Check and repair says how to bring it back.")
                    : cause === "unreadable" ? (m && m.problem || qsTr("Elite couldn’t read its settings right now."))
                    : cause === "unknown" ? (st.detail || qsTr("Its state couldn’t be read."))
                    : cause === "needs-relogin" ? qsTr("GNOME finishes loading it the next time you log in.")
                    : Store.outdatedText(ids[0])
                // The reason once, when it is the same for all of them.
                function sameDetail() {
                    var why = st.detail || ""
                    return why !== "" && ids.every(function(id) { return Store.status(id).detail === why }) ? why
                         : qsTr("The state of %1 couldn’t be read.").arg(names)
                }
                readonly property string errors: !stopped ? "" : !many ? (st.detail || "")
                    : ids.map(function(id) { return Store.module(id).name + ": " + (Store.status(id).detail || "") }).join("\n")
                detail: errors
                // GNOME never runs a failed extension again in the same session (it won't
                // re-enable it, and ReloadExtension isn't supported), so the way back is a new login.
                Button {
                    visible: pc.cause === "install" && !pc.many
                    objectName: "install-" + pc.ids[0]
                    kind: pc.leads ? "primary" : "secondary"
                    busy: pc.installing
                    text: pc.installing ? qsTr("Installing…") : qsTr("Install")
                    Accessible.name: pc.installing ? qsTr("Installing %1").arg(pc.name) : qsTr("Install %1").arg(pc.name)
                    iconName: "download"
                    onClicked: Store.installModule(pc.ids[0])
                }
                Button {
                    visible: pc.undoable
                    objectName: "goBack-" + pc.ids[0]
                    kind: pc.leads ? "primary" : "secondary"
                    busy: Store.undoing(pc.ids[0], false)
                    text: Store.goBackText(pc.ids[0])
                    Accessible.name: pc.name + ": " + text
                    onClicked: ov.openUndo(pc.ids[0], this, visualFocus)
                }
                Button {
                    visible: pc.cause === "missing" || pc.cause === "unreadable" || pc.cause === "unknown" || pc.cause === "install" && pc.many
                    objectName: "checkRepair"
                    kind: pc.leads ? "primary" : "secondary"
                    text: qsTr("Check and repair…")
                    Accessible.description: pc.title
                    onClicked: ov.openRepair(this, visualFocus)
                }
                Button {
                    visible: pc.stopped || pc.cause === "needs-relogin"
                    objectName: "logOut-" + (pc.many ? pc.cause : pc.ids[0])
                    text: qsTr("Log out…")
                    Accessible.name: !pc.stopped ? text : pc.many ? qsTr("Log out, so GNOME starts them again")
                                                                  : qsTr("Log out, so GNOME starts %1 again").arg(pc.name)
                    iconName: "log-out"
                    onClicked: Store.logOut()
                }
                Button {
                    visible: pc.stopped
                    kind: "plain"
                    text: pc.detailShown ? qsTr("Hide details") : qsTr("Details")
                    Accessible.name: pc.many ? (pc.detailShown ? qsTr("Hide the errors") : qsTr("Show the errors"))
                                   : pc.detailShown ? qsTr("Hide the error from %1").arg(pc.name)
                                                    : qsTr("Show the error from %1").arg(pc.name)
                    iconName: pc.detailShown ? "chevron-up" : "chevron-down"
                    trailingIcon: true
                    onClicked: pc.detailShown = !pc.detailShown
                }
                Button {
                    visible: pc.stopped
                    kind: "plain"
                    text: pc.many ? qsTr("Copy errors") : qsTr("Copy error")
                    Accessible.name: pc.many ? text : qsTr("Copy the error from %1").arg(pc.name)
                    iconName: "copy"
                    onClicked: {
                        Store.copyText(pc.errors)
                        Store.note(pc.many ? qsTr("Copied the errors") : qsTr("Copied the error from %1").arg(pc.name), null)
                    }
                }
                Button {
                    visible: pc.cause === "outdated"
                    objectName: "seeUpdates-" + (pc.many ? pc.cause : pc.ids[0])
                    kind: pc.leads && !pc.undoable ? "primary" : "secondary"
                    text: qsTr("See updates")
                    onClicked: ov.navigate("updates")
                }
                Button {
                    visible: pc.cause === "waits-for-author" && !pc.many && !!pc.m && !!pc.m.homepage
                    kind: "secondary"
                    text: qsTr("Project page")
                    iconName: "external-link"
                    trailingIcon: true
                    Accessible.name: qsTr("%1’s project page, opens in your browser").arg(pc.name)
                    onClicked: Store.openLink(pc.m.homepage)
                }
            }
        }

        // From your other computers: entries that run commands, another setup in the same folder, or this one's gone.
        AttentionCard {
            id: sameCard
            objectName: "sameCard"
            visible: ov.showSame
            readonly property string why: Store.sameSetup.why
            readonly property bool wiped: why === "wiped"
            readonly property var who: ov.held.length ? ov.held[0] : ({ id: "", name: "", from: "" })
            module: why === "" ? Store.module(who.id) : null
            tone: wiped ? "warning" : "info"
            title: wiped ? qsTr("Your settings here are gone")
                 : why === "met" ? qsTr("Whose setup should your computers share?")
                 : ov.held.length === 1 ? qsTr("%1 got new entries on %2").arg(who.name).arg(who.from)
                 : qsTr("%1 got new entries on your other computers").arg(Store.names(ov.held.map(function(h) { return h.id })))
            body: Theme.tidy(wiped ? qsTr("They went back to the defaults, and not by anything you did in Elite. Elite can bring them back.")
                                   : why === "met" ? qsTr("There’s a setup from %1 in the shared folder too. Nothing is shared until you pick one.").arg(Store.sameSetup.names)
                                   : qsTr("They run commands when you pick them, so Elite asks you before it uses them here."))
            Button {
                objectName: "sameReview"
                kind: ov.leadsWith(sameCard) ? "primary" : "secondary"
                text: sameCard.wiped ? qsTr("Bring them back…") : sameCard.why === "met" ? qsTr("Choose…") : qsTr("Review…")
                Accessible.name: sameCard.wiped ? qsTr("Bring your settings back") : sameCard.why === "met" ? qsTr("Choose whose setup your computers share")
                                                : qsTr("Review the new entries")
                onClicked: ov.openSame(this, visualFocus)
            }
        }

        // The next system update would turn modules off (Arch, a GNOME that Elite isn't ready for): said before the command.
        AttentionCard {
            objectName: "waitCard"
            visible: ov.showWait
            tone: "warning"
            title: qsTr("Wait with your next system update")
            body: Store.update.warning || ""
        }

        AttentionCard {
            id: updateCard
            readonly property var u: Store.update
            visible: ov.showUpdate
            image: ov.appIcon
            tone: "info"
            title: u.method === "pacman" ? (u.many ? qsTr("Updates are available") : qsTr("%1 is available").arg(u.what))
                                         : (u.many ? qsTr("Updates are ready to install") : qsTr("%1 is ready to install").arg(u.what))
            body: u.method === "pacman" ? qsTr("On Arch, Elite updates with the rest of your system. Run this in a terminal:")
                                        : qsTr("Your settings stay as they are.")
            CommandBox {
                visible: updateCard.u.method === "pacman"
                command: updateCard.u.command
                maxWidth: updateCard.width - 80
            }
            Button {
                visible: updateCard.u.method !== "pacman"
                kind: ov.leadsWith(updateCard) ? "primary" : "secondary"
                text: qsTr("Update now")
                Accessible.name: updateCard.u.many ? qsTr("Install the updates") : qsTr("Install %1").arg(updateCard.u.what)
                onClicked: ov.navigate("updates")
            }
            Button {
                visible: updateCard.u.method !== "pacman"
                kind: "plain"
                objectName: "overviewWhatsNew"
                text: qsTr("What’s new…")
                Accessible.name: qsTr("What’s new in the updates")
                onClicked: ov.openWhatsNew(this, visualFocus)
            }
        }

        AttentionCard {
            id: glassCard
            visible: ov.showLoginGlass
            module: Store.module("fedora-glass")
            tone: ov.loginGlassOn ? "success" : Store.loginGlassWarn ? "warning" : "info"
            title: ov.loginGlassOn ? qsTr("The glass login screen is on") : Store.loginGlass ? Store.loginGlass.title : ""
            body: ov.loginGlassOn ? (Store.loginGlassMessage || qsTr("Log out and back in once and it stays on."))
                : Store.loginGlass ? Store.loginGlass.why + " " + qsTr("Turning it on asks for your password.") : ""
            note: ov.loginGlassOn ? "" : Store.loginGlassNote
            Button {
                visible: ov.loginGlassOn
                kind: ov.leadsWith(glassCard) ? "primary" : "secondary"
                text: qsTr("Done")
                Accessible.name: qsTr("Done, hide this card")
                onClicked: {
                    ov.closingCard(glassCard, qsTr("Card hidden"), visualFocus,
                                   function() { return Store.loginGlassDone() })
                }
            }
            Button {
                visible: !ov.loginGlassOn
                kind: ov.leadsWith(glassCard) ? "primary" : "secondary"
                text: qsTr("Turn on")
                Accessible.name: qsTr("Turn on the glass login screen")
                busy: Store.loginGlassPhase === "working"
                onClicked: Store.loginGlassTurnOn()
            }
            Button {
                visible: !ov.loginGlassOn
                kind: "plain"
                text: qsTr("No thanks")
                Accessible.name: qsTr("No thanks, leave the login screen as it is")
                enabled: Store.loginGlassPhase !== "working"      // the password prompt is open
                onClicked: {
                    ov.closingCard(glassCard, qsTr("The login screen stays as it is"), visualFocus,
                                   function() { return Store.loginGlassDismiss() })
                }
            }
        }

        AttentionCard {
            id: takeoverCard
            visible: ov.showTakeover
            tone: "info"
            iconName: "package"
            title: Store.takeoverInto !== ""
                   ? Store.plural(qsTr("%2 now does the work of %1 extension(s)"), Store.takeover.length)
                       .arg(Store.count(Store.takeover.length)).arg(Store.takeoverInto)
                   : Store.plural(qsTr("Elite took over %1 extension(s) you already had"), Store.takeover.length)
                       .arg(Store.count(Store.takeover.length))
            body: Store.takeoverInto !== "" ? qsTr("Your settings came along, and what you had off stays off. ")
                                               + (Store.takeoverSaved ? qsTr("The old ones go once %1 has started.").arg(Store.takeoverInto) : qsTr("The old ones are removed."))
                : Store.takeoverAllSaved ? qsTr("Your settings and on or off choices came along. Your own copies are saved, in case you want one back.")
                : qsTr("Your settings and on or off choices came along. Review shows what happened to each.")
            Button {
                objectName: "reviewTakeover"
                text: qsTr("Review…")
                Accessible.name: qsTr("Review the extensions Elite took over")
                onClicked: ov.openTakeover()
            }
            Button {
                kind: "plain"
                text: qsTr("Got it")
                Accessible.name: qsTr("Got it, hide this notice")
                onClicked: {
                    ov.closingCard(takeoverCard, Store.takeoverSaved ? qsTr("Notice hidden. It stays in the main menu.") : qsTr("Notice hidden."), visualFocus,
                                   function() { return Store.markTakeoverSeen() })
                }
            }
        }
    }

    // ---- your desktop and your changes ------------------------------------------------------------
    // Side by side on a wide window; on a smaller one the map keeps the whole width, with your
    // changes and the setup card next to each other under it.
    Item {
        id: duo
        visible: !ov.noModules          // no modules: nothing to map, and the card above says why
        width: parent.width
        readonly property bool beside: ov.changesBeside
        // The list keeps what its rows need (values sit under the names there); the map takes the rest.
        readonly property real leftW: beside ? Math.min(ov.mapFitW, width - Theme.s6 - ov.listMin) : width
        readonly property real sideW: width - leftW - Theme.s6
        // Under the map: the setup card beside the changes, where both have room.
        readonly property bool pair: !beside && width >= 760 * Math.max(1, 0.8 * Theme.textScale)
        readonly property real pairW: Math.max(ov.listMin, Math.round((width - Theme.s6) * 0.36))
        readonly property real below: deskCol.height + Theme.s6
        readonly property real rightH: pair ? Math.max(changes.y + changes.height, carry.y + carry.height) : carry.y + carry.height
        height: beside ? Math.max(deskCol.height, rightH) : rightH
    // ---- the desktop ----------------------------------------------------------------------------
    Column {
        id: deskCol
        width: duo.leftW
        spacing: Theme.s3
        Label {
            visible: !ov.showMap        // the map says what it is; the list needs a name
            text: qsTr("Your desktop")
            role: "headline"
            width: parent.width
            leftPadding: Theme.s1
            Accessible.role: Accessible.Heading
        }
        Item {
            id: desk
            width: parent.width
            // The list shows only when the sidebar can't be the legend, or when there is no map.
            readonly property bool listShown: !ov.legendInSidebar || !ov.showMap
            readonly property bool beside: ov.showMap && listShown && ov.sideBySide
            readonly property real legendW: beside ? Math.round(Math.max(264, width * 0.31)) : width
            readonly property real mapW: !ov.showMap ? 0 : (beside ? width - legendW - Theme.s5 : width)
            height: beside ? Math.max(map.height, legend.height)
                           : (ov.showMap ? map.height : 0) + (listShown ? (ov.showMap ? Theme.s4 : 0) + legend.height : 0)

            DesktopMap {
                id: map
                objectName: "overviewMap"
                visible: ov.showMap
                width: desk.mapW
                height: implicitHeight
                legendOnLeft: ov.legendInSidebar
                wallpaper: ov.wallpaper
                pictureOptions: ov.pictureOptions
                primaryColor: ov.primaryColor
                secondaryColor: ov.secondaryColor
                shadingType: ov.shadingType
                screenSize: ov.screenSize
                buttonLayout: ov.buttonLayout
                hoverModule: ov.hoverModule
                onHovered: function(id) { ov.hovered(id) }
                onActivated: function(id) { ov.navigate(id) }
            }

            Card {
                id: legend
                visible: desk.listShown
                x: desk.beside ? desk.mapW + Theme.s5 : 0
                y: desk.beside || !ov.showMap ? 0 : map.height + Theme.s4
                width: desk.legendW
                readonly property real rowH: desk.beside ? Math.max(Math.round(Theme.lineHeight(Theme.bodySize)) + 12, Math.floor((map.height - 8) / 9))
                                                         : (ov.showMap ? 40 : 52)
                height: legendList.contentHeight + 8
                ListView {
                    id: legendList
                    objectName: "overviewList"
                    // Role words show on every row or on none, so the column stays even. With large text
                    // they step aside rather than cut a module's name.
                    property bool allRolesFit: true
                    function checkRoles() {
                        var kids = contentItem.children, ok = true
                        for (var i = 0; i < kids.length; i++) if (kids[i].roleFits === false) ok = false
                        allRolesFit = ok
                    }
                    x: 4; y: 4
                    width: parent.width - 8
                    height: contentHeight
                    interactive: false
                    activeFocusOnTab: true
                    keyNavigationEnabled: true
                    currentIndex: -1
                    // Only the modules Elite has (Store.modules is set once, at start: the rows aren't remade).
                    model: ["everbar", "spawn", "trayicons", "wheelguard", "clipperino", "soundmix",
                            "fedora-glass"].filter(function(id) { return Store.module(id) !== null })
                    Accessible.role: Accessible.List
                    Accessible.name: qsTr("Modules on your desktop")
                    onActiveFocusChanged: {
                        if (activeFocus && currentIndex < 0) currentIndex = 0
                        ov.hovered(activeFocus && currentIndex >= 0 ? model[currentIndex] : "")
                    }
                    onCurrentIndexChanged: if (activeFocus) ov.hovered(model[currentIndex])
                    Keys.onReturnPressed: ov.navigate(model[currentIndex])
                    Keys.onSpacePressed: ov.navigate(model[currentIndex])
                    highlightMoveDuration: Theme.reduceMotion ? 0 : 140
                    highlight: Rectangle {
                        radius: Theme.radiusControl
                        color: "transparent"
                        border.width: 2
                        border.color: Theme.focusRing
                        visible: legendList.activeFocus
                    }
                    delegate: T.ItemDelegate {
                        id: lr
                        required property string modelData
                        required property int index
                        readonly property var m: Store.module(modelData)
                        readonly property string st: { ov.rev; return Store.status(modelData).state }
                        readonly property bool lit: ov.hoverModule === modelData
                        readonly property bool roleFits: lrIcon.x + lrIcon.width + Theme.s3 + lrName.implicitWidth
                                                         + Theme.s3 + roleWords.implicitWidth + Theme.s2 <= width
                        onRoleFitsChanged: legendList.checkRoles()
                        Component.onCompleted: legendList.checkRoles()
                        width: legendList.width
                        height: legend.rowH
                        focusPolicy: Qt.NoFocus
                        hoverEnabled: true
                        Accessible.role: Accessible.ListItem
                        Accessible.name: m.name + ", " + roleWords.text + (st !== "on" ? ", " + status.cur.text : "")
                        Accessible.description: map.describe(modelData)
                        onHoveredChanged: ov.hovered(hovered ? modelData : "")
                        onClicked: ov.navigate(modelData)
                        background: Rectangle {
                            radius: Theme.radiusControl
                            color: lr.down ? Theme.pressed : (lr.lit ? Theme.hover : "transparent")
                            Behavior on color { ColorAnimation { duration: Theme.fast } }
                        }
                        contentItem: Item {
                            ModuleIcon {
                                id: lrIcon
                                x: Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                module: lr.m
                                size: ov.showMap ? 24 : 32
                                muted: lr.st === "off" || lr.st === "not-installed"
                            }
                            Column {
                                anchors.left: lrIcon.right
                                anchors.leftMargin: Theme.s3
                                anchors.right: tail.left
                                anchors.rightMargin: Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                Label { id: lrName; text: lr.m.name; width: parent.width; wrapMode: Text.NoWrap; elide: Text.ElideRight; Accessible.ignored: true }
                                Label {
                                    visible: !ov.showMap
                                    text: map.describe(lr.modelData)
                                    role: "caption"; dim: true
                                    width: parent.width; wrapMode: Text.NoWrap; elide: Text.ElideRight
                                    Accessible.ignored: true
                                }
                            }
                            Item {
                                id: tail
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.max(roleWords.visible ? roleWords.implicitWidth : 0, status.visible ? status.implicitWidth : 0)
                                height: 20
                                Label {
                                    id: roleWords
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: lr.st === "on" && ov.showMap && legendList.allRolesFit
                                    role: "caption"
                                    dim: true
                                    wrapMode: Text.NoWrap
                                    text: map.roles[lr.modelData]
                                    Accessible.ignored: true
                                }
                                StatusLine {
                                    id: status
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: lr.st !== "on"
                                    status: lr.st
                                    compact: true
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // First run, wide window: the welcome in the list's place, its top level with the map's.
    WelcomeCard {
        id: welcomeSide
        side: true
        visible: ov.welcomeBeside
        x: duo.leftW + Theme.s6
        y: desk.y
        width: duo.sideW
    }

    // ---- your changes ---------------------------------------------------------------------------
    Section {
        id: changes
        visible: !ov.welcomeBeside
        x: duo.beside ? duo.leftW + Theme.s6 : 0
        y: duo.beside ? 0 : duo.below
        width: duo.beside ? duo.sideW : duo.pair ? duo.width - duo.pairW - Theme.s6 : duo.width
        // Beside the map the list is narrow: each row puts its value under its name.
        readonly property bool narrow: width < 440
        prominent: true
        title: qsTr("Your changes")
        readonly property var list: { ov.rev; return Store.allChanges() }
        description: list.length ? qsTr("Settings you changed from Elite’s defaults. Updates keep them.") : ""
        Item {
            visible: changes.list.length === 0
            width: parent.width
            height: emptyCol.implicitHeight + 2 * Theme.s6
            Column {
                id: emptyCol
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * Theme.s6, 420)
                spacing: Theme.s1
                Icon { name: "sliders-horizontal"; size: 22; color: Theme.fgDim; anchors.horizontalCenter: parent.horizontalCenter }
                Item { width: 1; height: Theme.s1 }
                Label { text: qsTr("Nothing changed yet"); strong: true; width: parent.width; horizontalAlignment: Text.AlignHCenter }
                Label {
                    text: Theme.tidy(qsTr("Settings you change show up here, with a quick way back to Elite’s defaults."))
                    dim: true; width: parent.width; horizontalAlignment: Text.AlignHCenter
                }
            }
        }
        // A reset removes its row. Focus (when it was on that row's reset button) goes to the row
        // now in its place, else the one above, else the section's heading; the toast says
        // "Reset Frost" with Undo.
        function resetAt(i, mid, key, byKeys, hadFocus) {
            ov.resetSetting(mid, key)
            if (Store.isChanged(mid, key) || !hadFocus) return       // it stayed (Store said why), or focus was elsewhere
            Qt.callLater(function() {
                var n = changesRep.count
                if (n === 0) { changes.focusTitle(byKeys); return }
                var it = changesRep.itemAt(Math.min(i, n - 1))
                if (it) it.focusRow(byKeys)
            })
        }
        Repeater {
            id: changesRep
            model: changes.list
            // A row opens the module; the reset button beside it (not inside it, so a screen
            // reader meets two separate buttons) puts that one setting back.
            Item {
                id: crRow
                required property var modelData
                required property int index
                width: parent.width
                height: cr.height
                function focusRow(byKeys) { cr.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason) }
            T.ItemDelegate {
                id: cr
                readonly property var modelData: crRow.modelData
                readonly property int index: crRow.index
                readonly property var m: Store.module(modelData.mid)
                width: parent.width
                height: Math.max(56, crText.implicitHeight + 2 * Theme.s3)
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.Button
                readonly property var current: { ov.rev; return Store.value(modelData.mid, modelData.key) }
                readonly property bool moved: Store.reordered(modelData.spec, current)   // says it all itself
                Accessible.name: moved ? qsTr("%1, %2: %3").arg(m.name).arg(modelData.spec.title)
                                             .arg(Store.describeChanged(modelData.spec, current))
                                       : qsTr("%1, %2: %3. Elite default: %4").arg(m.name).arg(modelData.spec.title)
                                             .arg(Store.describeChanged(modelData.spec, current))
                                             .arg(Store.describeDefault(modelData.spec, current))
                onClicked: ov.navigate(modelData.mid)
                background: Rectangle {
                    color: cr.down ? Theme.pressed : (cr.hovered ? Theme.hover : "transparent")
                    topLeftRadius: cr.index === 0 ? Theme.radiusCard : 0
                    topRightRadius: cr.index === 0 ? Theme.radiusCard : 0
                    bottomLeftRadius: cr.index === changes.list.length - 1 ? Theme.radiusCard : 0
                    bottomRightRadius: cr.index === changes.list.length - 1 ? Theme.radiusCard : 0
                    Rectangle {
                        visible: cr.index < changes.list.length - 1
                        anchors.bottom: parent.bottom
                        x: Theme.s4 + 32
                        width: parent.width - x
                        height: Theme.hairline
                        color: Theme.divider
                    }
                }
                FocusRing { target: cr; controlRadius: Theme.radiusCard - 4; anchors.margins: 2 }
                contentItem: Item {
                    ModuleIcon {
                        id: crIcon
                        x: Theme.s4 - cr.leftPadding
                        anchors.verticalCenter: parent.verticalCenter
                        module: cr.m
                        size: 24
                    }
                    Column {
                        id: crText
                        anchors.left: crIcon.right
                        anchors.leftMargin: Theme.s3
                        anchors.right: changes.narrow ? parent.right : crValue.left
                        anchors.rightMargin: changes.narrow ? Theme.s3 - cr.rightPadding + 32 + Theme.s2 : Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        Label { text: cr.modelData.spec.title; width: parent.width; Accessible.ignored: true }
                        Label {
                            text: cr.moved ? (changes.narrow ? crValue.text : cr.m.name)
                                  : changes.narrow
                                  ? qsTr("%1 · Elite default: %2").arg(crValue.text).arg(Store.describeDefault(cr.modelData.spec, cr.current))
                                  : qsTr("%1 · Elite default: %2").arg(cr.m.name).arg(Store.describeDefault(cr.modelData.spec, cr.current))
                            role: "caption"; dim: true; width: parent.width
                            wrapMode: Text.Wrap
                            Accessible.ignored: true
                        }
                    }
                    Label {
                        id: crValue
                        visible: !changes.narrow
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s3 - cr.rightPadding + 32 + Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        text: Store.describeChanged(cr.modelData.spec, cr.current)
                        tabular: true
                        wrapMode: Text.NoWrap
                        Accessible.ignored: true
                    }
                }
            }
            IconButton {
                id: crReset
                anchors.right: parent.right
                anchors.rightMargin: Theme.s3
                anchors.verticalCenter: parent.verticalCenter
                width: 32; height: 32
                iconName: "rotate-ccw"
                iconSize: 15
                text: qsTr("Reset %1 to Elite’s default (%2)").arg(cr.modelData.spec.title)
                      .arg(Store.describe(cr.modelData.spec, cr.modelData.spec["default"]))
                tip: qsTr("Back to Elite default")
                onClicked: changes.resetAt(cr.index, cr.modelData.mid, cr.modelData.key, visualFocus, activeFocus)
            }
            }
        }
    }

    // ---- your setup, on your other computers ------------------------------------------------------
    // Under the changes (beside the map on a wide window, where the column has room): keep them the same through a
    // folder you already sync, or save your settings to a file and load it there. The main menu has the same three.
    Card {
        id: carry
        objectName: "setupCard"
        readonly property Item above: ov.welcomeBeside ? welcomeSide : changes
        readonly property var same: Store.sameSetup
        readonly property bool on: same.mode === "on" || same.why !== ""
        x: duo.beside ? duo.leftW + Theme.s6 : duo.pair ? duo.width - duo.pairW : 0
        y: duo.pair ? duo.below : above.y + above.height + Theme.s6
        width: duo.beside ? duo.sideW : duo.pair ? duo.pairW : duo.width
        height: carryCol.implicitHeight + 2 * Theme.s5
        Accessible.role: Accessible.Grouping
        Accessible.name: carryTitle.text
        Column {
            id: carryCol
            x: Theme.s5
            y: Theme.s5
            width: parent.width - 2 * Theme.s5
            spacing: Theme.s1
            Row {
                spacing: Theme.s2
                width: parent.width
                Icon {
                    id: carryIcon
                    name: !carry.on ? "copy" : carry.same.missing ? "triangle-alert" : "refresh-cw"
                    size: 18
                    color: carry.on && carry.same.missing ? Theme.warning : Theme.fgDim
                    anchors.verticalCenter: parent.verticalCenter
                }
                Label {
                    id: carryTitle
                    text: !carry.on ? qsTr("Your setup on other computers")
                        : carry.same.missing ? qsTr("Elite can’t find the shared folder")
                        : carry.same.why !== "" ? qsTr("Waiting for your answer")
                        : Store.followers !== "" ? qsTr("Kept the same as %1").arg(Store.followers)
                        : carry.same.waiting !== "" ? qsTr("Waiting for %1").arg(carry.same.waiting) : qsTr("Ready for your other computers")
                    strong: true
                    width: parent.width - carryIcon.width - Theme.s2
                    Accessible.role: Accessible.Heading
                }
            }
            Label {
                objectName: "setupCardText"
                width: parent.width
                dim: true
                role: "caption"
                text: Theme.tidy(!carry.on ? qsTr("Keep them all the same through a folder you already sync, or take your settings along in a file.")
                               : carry.same.missing ? qsTr("It was in %1. Your computers follow each other again as soon as it’s back.").arg(carry.same.place)
                               : carry.same.why !== "" ? qsTr("Nothing is shared until you have answered the question at the top of this page.")
                               : carry.same.last.title ? qsTr("Last change: %1, %2.").arg(carry.same.last.title).arg(carry.same.last.when)
                               : Store.followers !== "" ? qsTr("Change a setting on one and the others follow, through %1.").arg(carry.same.place)
                               : carry.same.waiting !== "" ? qsTr("Open Elite there and say whose setup your computers share.")
                               : qsTr("Open Elite there and pick the same folder, in %1.").arg(carry.same.place))
            }
            Item { width: 1; height: Theme.s2 }
            Flow {
                width: parent.width
                spacing: Theme.s2
                Button {
                    objectName: "overviewSame"
                    text: carry.on ? qsTr("Manage…") : qsTr("Keep them the same…")
                    Accessible.name: carry.on ? qsTr("Manage what is kept the same") : qsTr("Keep your computers the same")
                    onClicked: ov.openSame(this, visualFocus)
                }
                Row {                // the two for a file stay side by side
                    spacing: Theme.s2
                    Button {
                        objectName: "overviewSaveSetup"
                        text: qsTr("Save…")
                        Accessible.name: qsTr("Save your setup to a file")
                        onClicked: Store.saveSetup()
                    }
                    Button {
                        objectName: "overviewLoadSetup"
                        text: qsTr("Load…")
                        Accessible.name: qsTr("Load a setup from a file")
                        onClicked: ov.loadSetup(this, visualFocus)
                    }
                }
            }
        }
    }
    }

    // No version line here: Elite's version is on Updates and in About (with GNOME's).
}
