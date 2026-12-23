import QtQuick

// Updates: Elite and each of its modules are packages of the system's package manager; a module
// updates by itself when it has a new release. This page says where things stand, offers the one
// next step, and lists the modules you have. u.what names the one thing that is new ("Clipperino
// 2.0.4"); with more, u.many is true and u.message lists them.
Page {
    id: up
    // An action that couldn't start says why, in words (the bridge returns "" or a sentence).
    property url appIcon: "../assets/io.github.djshiye.Elite.svg"
    readonly property int rev: Store.revision
    readonly property var u: { rev; return Store.update }
    readonly property string phase: { rev; return Store.updatePhase }
    // One state, from the core's report plus what the app is doing.
    // "system": this Elite can't check or install by itself (its core isn't there), so the package
    // manager's own updates are the way.
    readonly property string kind: !Store.updatesAvailable ? "system"
                                 : phase === "checking" ? "checking"
                                 : phase === "installing" ? "installing"
                                 : phase === "installed" ? "installed"
                                 : phase === "failed" ? "failed"
                                 : u.method === "file" ? "file"
                                 : u.method === "pacman" ? (u.update_available === true ? "arch-ready" : "arch")
                                 : u.method === "none" ? "manual"
                                 : u.update_available === true ? "ready"
                                 : u.update_available === false ? "current" : "unknown"
    // States that offer a next step as buttons.
    readonly property bool hasActions: ["ready", "arch-ready", "installed", "failed", "current", "unknown"].indexOf(kind) >= 0
    title: qsTr("Updates")
    twoPane: true
    signal openWhatsNew(string id, Item from, bool byKeys)     // "": what the waiting update brings
    signal openUndo(string id, bool newest, Item from, bool byKeys)
    // Updated in the last two weeks and can be taken back, or taken back already.
    readonly property var lately: Store.modules.filter(function(m) { var u = Store.undoOf(m.id); return u.recent || u.skipping })
                                               .map(function(m) { return m.id })
    readonly property bool onlySkipped: lately.every(function(id) { return Store.undoOf(id).skipping })

    aside: Card {
        id: hero
        objectName: "updateHero"
        width: parent.width
        height: heroCol.implicitHeight + 2 * Theme.s8
        Column {
            id: heroCol
            x: Theme.s8
            y: Theme.s8
            width: parent.width - 2 * Theme.s8
            spacing: Theme.s4

            Item {
                width: 80; height: 80
                anchors.horizontalCenter: parent.horizontalCenter
                Image {
                    anchors.fill: parent
                    source: up.appIcon
                    sourceSize: Qt.size(160, 160)
                    smooth: true
                }
                Rectangle {   // the outcome, as a badge on the icon. Work in progress shows below instead.
                    visible: badgeIcon.name !== ""
                    width: 28; height: 28; radius: 14
                    x: parent.width - 22; y: parent.height - 22
                    color: up.kind === "failed" ? Theme.dangerFill
                         : up.kind === "unknown" ? Theme.warningFill
                         : up.kind === "installed" || up.kind === "current" ? Theme.successFill
                         : Theme.accentFill
                    border.width: 3
                    border.color: Theme.card
                    Icon {
                        id: badgeIcon
                        anchors.centerIn: parent
                        size: 14
                        weight: 2.8
                        color: up.kind === "unknown" ? Theme.warningGlyph : Theme.onFill
                        name: up.kind === "current" || up.kind === "installed" ? "check"
                            : up.kind === "ready" || up.kind === "arch-ready" ? "arrow-down-to-line"
                            : up.kind === "failed" ? "x"
                            : up.kind === "unknown" ? "exclamation-mark" : ""
                    }
                }
            }

            Column {
                width: parent.width
                spacing: Theme.s1
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    role: "title"
                    Accessible.role: Accessible.Heading
                    text: ({
                        "checking": qsTr("Checking for updates…"),
                        "installing": up.u.many ? qsTr("Installing updates…") : qsTr("Installing %1…").arg(up.u.what),
                        "installed": up.u.many ? qsTr("Updates are installed") : qsTr("%1 is installed").arg(up.u.what),
                        "failed": qsTr("Elite couldn’t update"),
                        "system": qsTr("Elite updates with your system"),
                        "file": qsTr("Elite can’t check for updates"),
                        "arch": qsTr("Elite updates with your system"),
                        "arch-ready": up.u.many ? qsTr("Updates are available") : qsTr("%1 is available").arg(up.u.what),
                        "manual": qsTr("Update Elite with your package manager"),
                        "ready": up.u.many ? qsTr("Updates are ready") : qsTr("%1 is ready").arg(up.u.what),
                        "current": qsTr("Elite is up to date"),
                        "unknown": qsTr("Elite couldn’t check for updates")
                    })[up.kind]
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    dim: true
                    tabular: true
                    text: Theme.tidy(({
                        "checking": qsTr("Asking your package manager. This takes a few seconds."),
                        "installing": qsTr("Don’t log out until this finishes. Your settings stay as they are."),
                        "installed": qsTr("Log out and back in to finish. GNOME loads the new modules when you log in."),
                        "failed": qsTr("Nothing changed: Elite %1 is still installed and working.").arg(up.u.installed),
                        "system": qsTr("Updates come with Elite’s package, through your system’s software updates. Elite %1 is installed.").arg(up.u.installed),
                        "file": up.u.message,
                        "arch": qsTr("On Arch, Elite comes with your regular system updates. Elite %1 is installed.").arg(up.u.installed),
                        "arch-ready": qsTr("On Arch, Elite updates with the rest of your system. Run this in a terminal:"),
                        "manual": up.u.command !== "" ? qsTr("Elite updates come with your system’s software updates. To update now, run this in a terminal:")
                                                      : qsTr("Elite updates come with your system’s software updates."),
                        "ready": up.u.many ? up.u.message : up.u.have !== "" ? qsTr("You have %1. Your settings stay as they are.").arg(up.u.have)
                                                                    : qsTr("Your settings stay as they are."),
                        "current": qsTr("Version %1 · Checked %2").arg(up.u.installed).arg(Store.checkedAt),
                        "unknown": qsTr("Elite %1 is installed and working. Your package manager said:").arg(up.u.installed)
                    })[up.kind])
                }
            }

            Rectangle {   // what went wrong, in the package manager's words
                visible: up.kind === "failed" || up.kind === "unknown"
                width: Math.min(parent.width, 520)
                height: errText.implicitHeight + 2 * Theme.s3
                anchors.horizontalCenter: parent.horizontalCenter
                radius: Theme.radiusControl
                color: Theme.sunken          // machine words look the same everywhere: like the command box
                border.width: Theme.hairline
                border.color: Theme.edge
                Text {
                    id: errText
                    x: Theme.s3; y: Theme.s3
                    width: parent.width - 2 * Theme.s3
                    text: up.kind === "failed" ? Store.updateError : up.u.message
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    font.family: "monospace"
                    font.pixelSize: Theme.captionSize
                    color: Theme.fg
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }

            Rectangle {   // read this before you update: above the command, never below it
                objectName: "updateWarning"
                visible: (up.u.warning || "") !== ""
                width: Math.min(parent.width, 520)
                height: warnText.implicitHeight + 2 * Theme.s3
                anchors.horizontalCenter: parent.horizontalCenter
                radius: Theme.radiusControl
                color: Theme.statusWash(Theme.warning)
                Accessible.role: Accessible.StaticText
                Accessible.name: warnText.text
                Icon { x: Theme.s3; y: Theme.s3 + 1; name: "triangle-alert"; size: 18; color: Theme.warning }
                Label {
                    id: warnText
                    x: Theme.s3 + 18 + Theme.s3
                    y: Theme.s3
                    width: parent.width - x - Theme.s3
                    wrapMode: Text.Wrap
                    text: Theme.tidy(up.u.warning || "")
                    Accessible.ignored: true
                }
            }

            CommandBox {
                visible: up.kind === "arch" || up.kind === "arch-ready" || (up.kind === "manual" && up.u.command !== "")
                command: up.u.command
                maxWidth: parent.width
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Item {   // the next step, or the work under way. One height, so the card never jumps.
                width: parent.width
                height: Theme.controlHeight
                visible: up.hasActions || up.kind === "checking" || up.kind === "installing"
                Spinner {
                    anchors.centerIn: parent
                    visible: up.kind === "checking"
                    running: visible
                    size: 20
                    Accessible.name: qsTr("Checking for updates")
                }
                ProgressBar {
                    visible: up.kind === "installing"
                    indeterminate: true
                    width: Math.min(parent.width, 320)
                    anchors.centerIn: parent
                    Accessible.name: qsTr("Installing")
                }
                Row {
                    id: actions
                    anchors.centerIn: parent
                    spacing: Theme.s2
                    visible: up.hasActions
                    Button {
                        visible: up.kind === "ready"
                        objectName: "updateNowButton"
                        kind: "primary"
                        text: qsTr("Update now")
                        onClicked: Store.installUpdate()
                    }
                    Button {
                        visible: up.kind === "ready" || up.kind === "arch-ready"
                        kind: "plain"
                        objectName: "updatesWhatsNew"
                        text: qsTr("What’s new…")
                        Accessible.name: qsTr("What’s new in the updates")
                        onClicked: up.openWhatsNew("", this, visualFocus)
                    }
                    Button {
                        visible: up.kind === "installed"
                        kind: "primary"
                        text: qsTr("Log out…")
                        iconName: "log-out"
                        onClicked: Store.logOut()
                    }
                    Button {
                        visible: up.kind === "failed"
                        kind: "primary"
                        text: qsTr("Try again")
                        onClicked: Store.installUpdate()
                    }
                    Button {
                        visible: up.kind === "current" || up.kind === "unknown"
                        text: qsTr("Check again")
                        iconName: "refresh-cw"
                        onClicked: Store.checkUpdates()
                    }
                    Button {
                        visible: up.kind === "failed" || up.kind === "unknown"
                        kind: "plain"
                        text: qsTr("Copy details")
                        iconName: "copy"
                        onClicked: { Store.copyText(Store.updateError || Store.update.message || ""); Store.note(qsTr("Copied the update details"), null) }
                    }
                }
            }
        }
    }

    Section {
        objectName: "recentlyUpdated"
        visible: up.lately.length > 0
        width: parent.width
        title: up.onlySkipped ? qsTr("Skipped updates") : qsTr("Recently updated")
        description: up.onlySkipped ? qsTr("You went back with these. Elite skips the version you didn’t want until a newer one is out.")
                                    : qsTr("If one doesn’t work as well as before, go back to the version you had. Your settings stay as they are.")
        Repeater {   // one for each module, so a row that comes or goes leaves the others (and the focus) alone
            model: Store.modules
            Loader {
                id: place
                required property var modelData
                active: up.lately.indexOf(modelData.id) >= 0
                visible: active
                width: parent.width
                sourceComponent: UpdateRow {
                    module: place.modelData
                    last: up.lately[up.lately.length - 1] === module.id
                    onPicked: function(newest, from, byKeys) { up.openUndo(module.id, newest, from, byKeys) }
                }
            }
        }
    }

    Section {
        width: parent.width
        title: qsTr("In Elite %1").arg(up.u.installed)
        description: qsTr("The %1 modules you have. Each one updates by itself when it has a new release. Pick one to see what’s new in it.").arg(Store.count(Store.modules.length))
        Repeater {
            model: Store.modules
            ActionRow {
                required property var modelData
                required property int index
                objectName: "whatsNew-" + modelData.id
                module: modelData
                title: modelData.name
                value: { Store.revision; return Store.installedVersion(modelData) }
                last: index === Store.modules.length - 1
                Accessible.name: modelData.name + ", " + Store.versionText(modelData)
                Accessible.description: qsTr("Shows what’s new in it")
                onClicked: up.openWhatsNew(modelData.id, this, visualFocus)
            }
        }
    }
}
