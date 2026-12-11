import QtQuick
import QtQuick.Templates as T

// Overview: what needs you first, then a true-scale map of your desktop, then the settings you
// changed. One sentence under the title says how things are. The sidebar is the map's legend;
// when the sidebar is hidden (a narrow window) or the map gives way, the list of modules shows.
Page {
    id: ov
    title: qsTr("Overview")
    subtitle: sentence()
    subtitleIcon: { rev; return Store.needsYou().length ? "circle-alert"
                         : (Store.update.update_available === true ? "arrow-down-to-line" : "circle-check") }
    subtitleColor: { rev; return Store.needsYou().length ? Theme.danger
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
    signal resetSetting(string mid, string key)
    readonly property int rev: Store.revision
    readonly property bool showMap: columnWidth >= 600     // the brief: at 640 px the map gives way to the list
    readonly property bool sideBySide: columnWidth >= 760
    // What the attention area shows, as plain conditions. (A card's own `visible` reads false while its
    // column is hidden, so the column must not be shown or hidden from its children's `visible`.)
    readonly property bool showUpdate: { rev; return Store.update.update_available === true && Store.updatePhase !== "installed" }
    readonly property bool showLoginGlass: { rev; return Store.loginGlass !== null && Store.loginGlassPhase !== "on" }
    readonly property bool showTakeover: { rev; return Store.takeover.length > 0 && !Store.takeoverSeen }

    function sentence() {
        rev
        var bad = Store.needsYou(), off = Store.offModules(), out = []
        var broken = bad.filter(function(id) { var s = Store.status(id).state; return s === "error" || s === "outdated" })
        var relog = bad.filter(function(id) { return Store.status(id).state === "needs-relogin" })
        if (broken.length) out.push(broken.length === 1 ? qsTr("%1 needs attention.").arg(Store.names(broken))
                                                         : qsTr("%1 need attention.").arg(Store.names(broken)))
        if (Store.update.update_available === true && Store.updatePhase !== "installed")
            out.push(qsTr("Elite %1 is available.").arg(Store.update.available))
        if (relog.length) out.push(qsTr("Log out to finish loading %1.").arg(Store.names(relog)))
        if (!out.length) {
            if (!off.length) return qsTr("All %1 modules are on and working.").arg(Store.count(Store.modules.length))
            return off.length === 1 ? qsTr("%1 is off. Everything else is on and working.").arg(Store.names(off))
                                    : qsTr("%1 are off. Everything else is on and working.").arg(Store.names(off))
        }
        return out.join(" ")
    }

    // ---- first run ----------------------------------------------------------------------------
    Card {
        id: welcome
        visible: Store.firstRun
        width: parent.width
        height: welcomeRow.implicitHeight + 2 * Theme.s5
        Item {
            id: welcomeRow
            x: Theme.s5
            y: Theme.s5
            width: parent.width - 2 * Theme.s5
            implicitHeight: Math.max(56, welcomeText.implicitHeight)
            Image {
                id: welcomeIcon
                width: 56; height: 56
                source: ov.appIcon
                sourceSize: Qt.size(112, 112)
                smooth: true
            }
            Column {
                id: welcomeText
                anchors.left: welcomeIcon.right
                anchors.leftMargin: Theme.s4
                anchors.right: parent.right
                spacing: Theme.s1
                Label { text: qsTr("Elite is set up"); role: "headline"; width: parent.width; Accessible.role: Accessible.Heading }
                Label {
                    width: parent.width
                    dim: true
                    text: Theme.tidy(qsTr("The map shows what each module does on your desktop. To change one, pick it on the left or search for any setting."))
                }
                Item { width: 1; height: Theme.s2 }
                Button { text: qsTr("Got it"); onClicked: Store.dismissWelcome() }
            }
        }
    }

    // ---- needs you ----------------------------------------------------------------------------
    Column {
        id: attention
        width: parent.width
        spacing: Theme.s3
        visible: problems.count > 0 || ov.showUpdate || ov.showLoginGlass || ov.showTakeover
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Needs you")

        Repeater {
            id: problems
            model: { ov.rev; return Store.needsYou() }
            AttentionCard {
                id: pc
                required property string modelData
                readonly property var st: Store.status(modelData)
                readonly property var m: Store.module(modelData)
                module: m
                tone: st.state === "error" ? "danger" : "warning"
                title: st.state === "error" ? qsTr("%1 stopped working").arg(m.name)
                     : st.state === "outdated" ? qsTr("%1 needs an update").arg(m.name)
                     : qsTr("Log out to finish loading %1").arg(m.name)
                body: st.state === "error" ? qsTr("It ran into an error. Try again turns it off and back on.")
                    : st.state === "outdated" ? qsTr("This version doesn’t support GNOME %1 yet. An Elite update brings one that does.").arg(Store.gnomeVersion)
                    : qsTr("GNOME finishes loading it the next time you log in.")
                detail: st.state === "error" ? st.detail : ""
                Button {
                    visible: pc.st.state === "error"
                    text: qsTr("Try again")
                    Accessible.name: qsTr("Try %1 again").arg(pc.m.name)
                    iconName: "refresh-cw"
                    onClicked: Store.setEnabled(pc.modelData, true)
                }
                Button {
                    visible: pc.st.state === "error"
                    kind: "plain"
                    text: pc.detailShown ? qsTr("Hide details") : qsTr("Details")
                    Accessible.name: pc.detailShown ? qsTr("Hide the error from %1").arg(pc.m.name)
                                                    : qsTr("Show the error from %1").arg(pc.m.name)
                    iconName: pc.detailShown ? "chevron-up" : "chevron-down"
                    trailingIcon: true
                    onClicked: pc.detailShown = !pc.detailShown
                }
                Button {
                    visible: pc.st.state === "error"
                    kind: "plain"
                    text: qsTr("Copy error")
                    Accessible.name: qsTr("Copy the error from %1").arg(pc.m.name)
                    iconName: "copy"
                }
                Button {
                    visible: pc.st.state === "outdated"
                    text: qsTr("See updates")
                    onClicked: ov.navigate("updates")
                }
                Button {
                    visible: pc.st.state === "needs-relogin"
                    text: qsTr("Log out…")
                    iconName: "log-out"
                }
            }
        }

        AttentionCard {
            id: updateCard
            readonly property var u: Store.update
            visible: ov.showUpdate
            image: ov.appIcon
            tone: "info"
            title: u.method === "pacman" ? qsTr("Elite %1 is available").arg(u.available)
                                         : qsTr("Elite %1 is ready to install").arg(u.available)
            body: u.method === "pacman" ? qsTr("On Arch, Elite updates with the rest of your system. Run this in a terminal:")
                                        : qsTr("All nine modules update together, tested as one.")
            CommandBox {
                visible: updateCard.u.method === "pacman"
                command: updateCard.u.command
                width: Math.min(360, updateCard.width - 80)
            }
            Button {
                visible: updateCard.u.method !== "pacman"
                kind: "primary"
                text: qsTr("Update now")
                Accessible.name: qsTr("Update Elite to %1").arg(updateCard.u.available)
                onClicked: ov.navigate("updates")
            }
            Button {
                visible: updateCard.u.method !== "pacman"
                kind: "plain"
                text: qsTr("What’s new")
                iconName: "external-link"
                trailingIcon: true
            }
        }

        AttentionCard {
            id: glassCard
            visible: ov.showLoginGlass
            module: Store.module("fedora-glass")
            tone: "info"
            title: Store.loginGlass ? Store.loginGlass.title : ""
            body: Store.loginGlass ? Store.loginGlass.why + " " + qsTr("Turning it on asks for your password.") : ""
            Button {
                kind: "primary"
                text: qsTr("Turn on")
                Accessible.name: qsTr("Turn on the glass login screen")
                busy: Store.loginGlassPhase === "working"
                onClicked: Store.loginGlassTurnOn()
            }
            Button {
                kind: "plain"
                text: qsTr("No thanks")
                Accessible.name: qsTr("No thanks, leave the login screen as it is")
                onClicked: Store.loginGlassDismiss()
            }
        }

        AttentionCard {
            id: takeoverCard
            visible: ov.showTakeover
            tone: "info"
            iconName: "package"
            title: qsTr("Elite took over %1 extensions you already had").arg(Store.count(Store.takeover.length))
            body: qsTr("Your settings and on or off choices came along. Your own copies are saved, in case you want one back.")
            Button {
                text: qsTr("Details")
                Accessible.name: qsTr("Details about the extensions Elite took over")
                onClicked: ov.openTakeover()
            }
            Button {
                kind: "plain"
                text: qsTr("Got it")
                Accessible.name: qsTr("Got it, hide this notice")
                onClicked: Store.markTakeoverSeen()
            }
        }
    }

    // ---- the desktop ----------------------------------------------------------------------------
    Column {
        width: parent.width
        spacing: Theme.s3
        Label {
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
                    model: ["dash-to-panel", "spawn", "trayicons", "wheelguard", "clipperino", "extension-list",
                            "fedora-glass", "just-perfection", "deja-window"]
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

    // ---- your changes ---------------------------------------------------------------------------
    Section {
        id: changes
        width: parent.width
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
        Repeater {
            model: changes.list
            // A row opens the module; the reset button beside it (not inside it, so a screen
            // reader meets two separate buttons) puts that one setting back.
            Item {
                id: crRow
                required property var modelData
                required property int index
                width: parent.width
                height: cr.height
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
                Accessible.name: qsTr("%1, %2: %3. Elite default: %4").arg(m.name).arg(modelData.spec.title)
                                 .arg(Store.describe(modelData.spec, Store.value(modelData.mid, modelData.key)))
                                 .arg(Store.describe(modelData.spec, modelData.spec["default"]))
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
                        anchors.right: crValue.left
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        Label { text: cr.modelData.spec.title; width: parent.width; Accessible.ignored: true }
                        Label {
                            text: qsTr("%1 · Elite default: %2").arg(cr.m.name).arg(Store.describe(cr.modelData.spec, cr.modelData.spec["default"]))
                            role: "caption"; dim: true; width: parent.width
                            Accessible.ignored: true
                        }
                    }
                    Label {
                        id: crValue
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s3 - cr.rightPadding + 32 + Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        text: { ov.rev; return Store.describe(cr.modelData.spec, Store.value(cr.modelData.mid, cr.modelData.key)) }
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
                onClicked: ov.resetSetting(cr.modelData.mid, cr.modelData.key)
            }
            }
        }
    }

    Label {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        role: "caption"
        dim: true
        tabular: true
        text: qsTr("Elite %1 · GNOME %2").arg(Store.update.installed).arg(Store.gnomeVersion)
    }
}
