import QtQuick
import QtQuick.Templates as T

// A module: who made it and what it does, its on/off switch, what needs you, a live preview
// of the settings that change how it looks, then its settings in plain groups. Modules with
// many settings show the useful ones here and the rest under "All settings".
Page {
    id: mp
    property string moduleId: "fedora-glass"
    property url wallpaper: ""
    property url wallpaperBlur: ""
    signal askReset(string mid)
    signal openTakeover()
    signal openUndo(bool newest, Item from, bool byKeys)
    signal openRepair(Item from, bool byKeys)
    // Check and repair knows what is wrong and what helps, down to the command to run.
    component RepairButton: Button {
        objectName: "checkRepair"
        kind: "primary"
        text: qsTr("Check and repair…")
        onClicked: mp.openRepair(this, visualFocus)
    }
    readonly property int rev: Store.revision
    readonly property var mod: Store.module(moduleId)
    readonly property var st: { rev; return Store.status(moduleId) }
    readonly property bool unavailable: mod.available === false      // its settings couldn't be read
    readonly property bool ownCopy: st.ownCopy === true              // the person put their own copy back
    readonly property bool isOn: st.state !== "off" && st.state !== "not-installed"
    readonly property int changedCount: { rev; return Store.changedKeys(moduleId).length }
    readonly property var undo: Store.undoOf(moduleId)
    readonly property bool tookOver: { rev; return Store.takeoverEntries.some(function(e) { return (e.into || e.id) === moduleId && (e.canRestore || e.back) }) }
    readonly property int restCount: {
        var n = 0
        for (var i = 0; i < mod.sections.length; i++) if (!mod.sections[i].curated) n += mod.sections[i].rows.length
        return n
    }
    readonly property var shownSections: mod.sections.filter(function(s) { return s.curated })
    function groupTop(i) { var s = sectionRep.itemAt(i); return s ? s.mapToItem(contentItem, 0, 0).y : 0 }
    function focusGroup(i) {
        var s = sectionRep.itemAt(i), to = s ? s.nextItemInFocusChain(true) : null
        if (to) to.forceActiveFocus(Qt.TabFocusReason)
    }
    largeTitle: false
    titleItem: header
    focusHeading: modTitle
    title: mod.name
    toolbarModule: mod

    twoPane: true
    asideWants: stage.wants
    aside: Column {
        width: parent.width
        spacing: mp.beside ? Theme.s6 : Theme.s8

        // ---- header -------------------------------------------------------------------------------
        Item {
            id: header
            width: parent.width
            height: Math.max(icon.height, headText.implicitHeight)
            ModuleIcon {
                id: icon
                module: mp.mod
                size: 64
                muted: !mp.isOn
            }
            Column {
                id: headText
                anchors.left: icon.right
                anchors.leftMargin: Theme.s5
                anchors.right: onSwitch.left
                anchors.rightMargin: Theme.s5
                spacing: Theme.s1
                Heading {
                    id: modTitle
                    objectName: "pageHeading"
                    text: mp.mod.name
                    role: "title"
                    width: parent.width
                }
                Label {
                    text: Theme.tidy(mp.mod.summary)
                    dim: true
                    width: parent.width
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }
                Label {
                    text: mp.mod.credit + (Store.versionText(mp.mod) ? " · " + Store.versionText(mp.mod) : "")
                    role: "caption"
                    dim: true
                    width: parent.width
                    tabular: true
                }
            }
            Switch {
                id: onSwitch
                objectName: "moduleSwitch"
                anchors.right: parent.right
                y: Math.round((Theme.lineHeight(Theme.titleSize) - height) / 2) + 2
                checked: mp.isOn
                // GNOME doesn't run an outdated module either way, so its switch would only bounce back.
                enabled: mp.st.state !== "not-installed" && mp.st.state !== "unknown" && mp.st.state !== "outdated"
                visible: mp.st.state !== "checking"         // neither on nor off: nobody knows yet
                accessibleName: qsTr("%1, turn on or off").arg(mp.mod.name)
                onToggled: {
                    // Follows the module again either way: a switch that couldn't turn it on or off shows how it
                    // really is, and one whose service is still starting shows it as asked meanwhile.
                    Store.setEnabled(mp.moduleId, checked)
                    checked = Qt.binding(function() { return mp.isOn })
                }
            }
            StatusLine {
                objectName: "moduleChecking"
                visible: mp.st.state === "checking"
                status: "checking"
                anchors.right: parent.right
                anchors.verticalCenter: onSwitch.verticalCenter
            }
        }

        // ---- actions ------------------------------------------------------------------------------
        Flow {
            width: parent.width
            spacing: Theme.s2
            Button {
                objectName: "openSettingsButton"
                text: mp.mod.settingsUi === "app" ? qsTr("Open %1").arg(mp.mod.appName) : qsTr("Open settings window")
                iconName: "external-link"
                trailingIcon: true
                visible: mp.mod.hasPrefs
                enabled: mp.isOn || mp.mod.settingsUi === "app"
                onClicked: Store.openSettings(mp.mod.id)
            }
            Button {
                text: qsTr("Back to Elite defaults")
                iconName: "rotate-ccw"
                enabled: mp.changedCount > 0 && !mp.unavailable
                Accessible.description: Store.plural(qsTr("%n setting(s) changed", "", mp.changedCount), mp.changedCount)
                onClicked: mp.askReset(mp.moduleId)
            }
            IconButton {
                iconName: "ellipsis"
                id: moreButton
                visible: !!mp.mod.homepage || mp.tookOver || mp.undo.canGoBack === true      // a menu with nothing in it isn't shown
                objectName: "moduleMore"
                bordered: true
                text: qsTr("More for %1").arg(mp.mod.name)
                tip: qsTr("More")
                onClicked: moreMenu.open()
                T.Popup {
                    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
                    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
                    id: moreMenu
                    y: parent.height + 6
                    padding: 6
                    leftMargin: Theme.popupInsets.x
                    topMargin: Theme.popupInsets.y
                    rightMargin: Theme.popupInsets.width
                    bottomMargin: Theme.popupInsets.height
                    width: 248
                    // Focus goes into the menu as it opens, so a keyboard and a screen reader are in it at once;
                    // closing gives it back to the button.
                    focus: true
                    onOpened: (pageLink.visible ? pageLink : goBack.visible ? goBack : putBack).forceActiveFocus(Qt.PopupFocusReason)
                    background: Rectangle {
                        radius: Theme.radiusCard
                        color: Theme.floating
                        border.width: Theme.hairline
                        border.color: Theme.glassEdge
                    }
                    contentItem: Column {
                        ActionRow {
                            id: pageLink
                            visible: !!mp.mod.homepage
                            width: parent.width
                            title: qsTr("Project page")
                            trailingIcon: "external-link"
                            last: !mp.tookOver && !goBack.visible
                            Accessible.name: qsTr("%1’s project page, opens in your browser").arg(mp.mod.name)
                            onClicked: { moreMenu.close(); Store.openLink(mp.mod.homepage) }
                        }
                        ActionRow {
                            id: goBack
                            objectName: "menuGoBack"
                            visible: mp.undo.canGoBack === true
                            width: parent.width
                            title: Store.goBackText(mp.moduleId)
                            trailingIcon: ""
                            last: !mp.tookOver
                            onClicked: { var byKeys = visualFocus; moreMenu.close(); mp.openUndo(false, moreButton, byKeys) }
                        }
                        ActionRow {
                            id: putBack
                            visible: mp.tookOver
                            width: parent.width
                            title: Store.takeoverInto === mp.mod.name ? qsTr("Put an old extension back…") : qsTr("Put your own copy back…")
                            trailingIcon: ""
                            last: true
                            onClicked: { moreMenu.close(); mp.openTakeover() }
                        }
                    }
                }
            }
        }

        // ---- what needs you -----------------------------------------------------------------------
        AttentionCard {
            objectName: "unavailableCard"
            visible: mp.unavailable && mp.st.state !== "not-installed"      // that says it all
            tone: "warning"
            title: qsTr("%1’s settings aren’t available").arg(mp.mod.name)
            body: mp.mod.problem || qsTr("Elite couldn’t read its settings right now.")
            RepairButton { visible: mp.st.state !== "unknown" }     // that card has one
        }
        AttentionCard {
            objectName: "ownCopyCard"
            visible: mp.ownCopy
            tone: "info"
            iconName: "package"
            title: qsTr("You’re using your own copy of %1").arg(mp.mod.name)
            body: qsTr("Elite doesn’t update it while you do. Elite’s own copy is off.")
            Button {
                text: qsTr("Use Elite’s copy")
                Accessible.name: qsTr("Use Elite’s copy of %1").arg(mp.mod.name)
                onClicked: {
                    var byKeys = visualFocus
                    if (Store.useEliteCopy(mp.moduleId)) return     // Store said why
                    Qt.callLater(function() { mp.focusTitle(byKeys) })
                }
            }
        }
        AttentionCard {
            objectName: "skippingCard"
            visible: mp.undo.skipping === true
            tone: "info"
            iconName: "history"
            title: mp.undo.skips ? qsTr("Elite skips %1 %2").arg(mp.mod.name).arg(mp.undo.skips) : qsTr("Elite skips the newer %1").arg(mp.mod.name)
            body: Store.skippingText(mp.moduleId)
            Button {
                objectName: "skippingLogOut"
                visible: Store.waitsForLogin(mp.moduleId) && mp.st.state !== "needs-relogin"
                kind: "primary"
                text: qsTr("Log out…")
                iconName: "log-out"
                onClicked: Store.logOut()
            }
            Button {
                objectName: "useNewest"
                busy: Store.undoing(mp.moduleId, true)
                text: Store.useNewestText(mp.moduleId)
                Accessible.name: mp.mod.name + ": " + text
                onClicked: mp.openUndo(true, this, visualFocus)
            }
        }
        AttentionCard {
            id: errorCard
            objectName: "errorCard"
            visible: mp.st.state === "error"
            module: null
            tone: "danger"
            title: qsTr("%1 stopped working").arg(mp.mod.name)
            body: mp.undo.recent ? Store.brokenText(mp.moduleId)
                                 : qsTr("It ran into an error. GNOME starts it again when you log in. If it keeps happening, copy the error into a bug report.")
            detail: mp.st.detail || ""
            Button {
                objectName: "errorGoBack"
                visible: mp.undo.recent === true
                kind: "primary"
                busy: Store.undoing(mp.moduleId, false)
                text: Store.goBackText(mp.moduleId)
                Accessible.name: mp.mod.name + ": " + text
                onClicked: mp.openUndo(false, this, visualFocus)
            }
            // GNOME never runs a failed extension again in the same session: a new login does.
            Button {
                objectName: "logOut"
                text: qsTr("Log out…")
                Accessible.name: qsTr("Log out, so GNOME starts %1 again").arg(mp.mod.name)
                iconName: "log-out"
                onClicked: Store.logOut()
            }
            Button {
                kind: "plain"
                text: errorCard.detailShown ? qsTr("Hide details") : qsTr("Details")
                Accessible.name: errorCard.detailShown ? qsTr("Hide the error from %1").arg(mp.mod.name)
                                                       : qsTr("Show the error from %1").arg(mp.mod.name)
                iconName: errorCard.detailShown ? "chevron-up" : "chevron-down"
                trailingIcon: true
                onClicked: errorCard.detailShown = !errorCard.detailShown
            }
            Button {
                kind: "plain"
                text: qsTr("Copy error")
                Accessible.name: qsTr("Copy the error from %1").arg(mp.mod.name)
                iconName: "copy"
                onClicked: { Store.copyText(mp.st.detail || ""); Store.note(qsTr("Copied the error from %1").arg(mp.mod.name), null) }
            }
        }
        AttentionCard {
            objectName: "reloginCard"
            visible: mp.st.state === "needs-relogin"
            tone: "warning"
            iconName: "log-out"
            title: qsTr("Log out to finish loading %1").arg(mp.mod.name)
            body: qsTr("GNOME finishes loading it the next time you log in. Until then, some of it may not show.")
            Button { text: qsTr("Log out…"); iconName: "log-out"; onClicked: Store.logOut() }
        }
        AttentionCard {
            objectName: "outdatedCard"
            visible: mp.st.state === "outdated"
            tone: "warning"
            title: qsTr("%1 needs an update").arg(mp.mod.name)
            body: Store.outdatedText(mp.moduleId)
            Button {
                objectName: "outdatedGoBack"
                visible: mp.undo.recent === true
                kind: "primary"
                busy: Store.undoing(mp.moduleId, false)
                text: Store.goBackText(mp.moduleId)
                Accessible.name: mp.mod.name + ": " + text
                onClicked: mp.openUndo(false, this, visualFocus)
            }
            Button {
                visible: mp.mod.origin !== "third-party"
                text: qsTr("See updates")
                onClicked: mp.navigate("updates")
            }
        }
        AttentionCard {
            objectName: "notInstalledCard"
            visible: mp.st.state === "not-installed"
            tone: "warning"
            title: mp.st.canInstall || mp.st.installing ? qsTr("%1 isn’t installed yet").arg(mp.mod.name)
                                                        : qsTr("%1 isn’t installed").arg(mp.mod.name)
            body: mp.st.canInstall || mp.st.installing
                  ? qsTr("Elite installs it from extensions.gnome.org with your Elite settings. GNOME asks you to confirm.")
                  : qsTr("Its files are missing. Check and repair says how to bring it back.")
            Button {
                objectName: "install-" + mp.moduleId
                visible: mp.st.canInstall === true || mp.st.installing === true
                kind: "primary"
                busy: mp.st.installing === true
                text: mp.st.installing ? qsTr("Installing…") : qsTr("Install")
                Accessible.name: mp.st.installing ? qsTr("Installing %1").arg(mp.mod.name) : qsTr("Install %1").arg(mp.mod.name)
                iconName: "download"
                onClicked: Store.installModule(mp.moduleId)
            }
            RepairButton { visible: !mp.st.canInstall && !mp.st.installing }
        }
        AttentionCard {
            objectName: "unknownCard"
            visible: mp.st.state === "unknown"
            tone: "warning"
            title: qsTr("Elite can’t tell how %1 is doing").arg(mp.mod.name)
            body: mp.st.detail || qsTr("Its state couldn’t be read.")
            RepairButton {}
        }
        AttentionCard {
            objectName: "offCard"
            visible: mp.st.state === "off"
            tone: "info"
            iconName: "info"
            readonly property bool ready: !!mp.st.offer        // it can take over from older extensions (SwitchSheet)
            title: ready ? qsTr("%1 is ready when you are").arg(mp.mod.name) : qsTr("%1 is off").arg(mp.mod.name)
            body: ready ? mp.st.detail : qsTr("Its settings are kept, so it comes back just as you left it.")
            note: ready ? (mp.st.offer.names.length > 1 ? qsTr("Your settings move over, and the old extensions are removed at your next login.")
                                                          : qsTr("Your settings move over, and the old extension is removed at your next login."))
                 : mp.ownCopy ? "" : (mp.st.detail || "")      // why, when there is more to it
            Button { kind: "primary"; text: mp.st.offer ? qsTr("Switch to %1").arg(mp.mod.name) : qsTr("Turn on"); onClicked: Store.setEnabled(mp.moduleId, true) }
        }

        // ---- preview --------------------------------------------------------------------------
        ModuleStage {
            id: stage
            width: parent.width
            moduleId: mp.moduleId
            wallpaper: mp.wallpaper
            magnify: mp.beside
        }

        PageIndex {
            visible: mp.beside && mp.longBody && count > 1
            width: parent.width
            page: mp
            groups: mp.shownSections.map(function(s) { return { title: s.title, count: s.rows.length } })
        }
    }

    // ---- settings -----------------------------------------------------------------------------
    Repeater {
        id: sectionRep
        model: mp.shownSections
        Section {
            id: sec
            required property var modelData
            width: parent.width
            title: modelData.title
            // A module with many groups (Everbar) would have the graphics card draw them all in every frame. Those more
            // than half a view away aren't drawn: Qt Quick leaves out what is under a thousandth of opacity. It isn't 0,
            // because a screen reader takes that for hidden, and it has to find every setting.
            readonly property real pageY: parent ? parent.y + parent.parent.y + y : 0
            opacity: pageY < mp.contentY + 1.5 * mp.height && pageY + height > mp.contentY - 0.5 * mp.height ? 1 : 0.0005
            Repeater {
                model: sec.modelData.rows
                SettingRow {
                    required property var modelData
                    required property int index
                    moduleId: mp.moduleId
                    spec: modelData
                    last: index === sec.modelData.rows.length - 1
                }
            }
        }
    }

    Card {
        visible: mp.restCount > 0
        width: parent.width
        height: allRow.height
        ActionRow {
            id: allRow
            objectName: "allSettingsRow"
            width: parent.width
            title: qsTr("All settings")
            subtitle: qsTr("Everything %1 can do, %2 settings in all").arg(mp.mod.name).arg(mp.mod.settingCount)
            iconName: "sliders-horizontal"
            last: true
            onClicked: mp.navigate("all:" + mp.moduleId)
        }
    }
}
