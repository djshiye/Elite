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
    readonly property int rev: Store.revision
    readonly property var mod: Store.module(moduleId)
    readonly property var st: { rev; return Store.status(moduleId) }
    readonly property bool isOn: st.state !== "off" && st.state !== "not-installed"
    readonly property int changedCount: { rev; return Store.changedKeys(moduleId).length }
    readonly property bool tookOver: { rev; for (var i = 0; i < Store.takeover.length; i++) if (Store.takeover[i][0] === moduleId) return true; return false }
    readonly property int restCount: {
        var n = 0
        for (var i = 0; i < mod.sections.length; i++) if (!mod.sections[i].curated) n += mod.sections[i].rows.length
        return n
    }
    largeTitle: false
    titleItem: header
    title: mod.name
    toolbarModule: mod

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
            Label {
                text: mp.mod.name
                role: "title"
                width: parent.width
                Accessible.role: Accessible.Heading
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
            enabled: mp.st.state !== "not-installed" && mp.st.state !== "unknown"
            accessibleName: qsTr("%1, turn on or off").arg(mp.mod.name)
            onToggled: Store.setEnabled(mp.moduleId, checked)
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
        }
        Button {
            text: qsTr("Back to Elite defaults")
            iconName: "rotate-ccw"
            enabled: mp.changedCount > 0
            Accessible.description: Store.plural(qsTr("%n setting(s) changed", "", mp.changedCount), mp.changedCount)
            onClicked: mp.askReset(mp.moduleId)
        }
        IconButton {
            iconName: "ellipsis"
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
                background: Rectangle {
                    radius: Theme.radiusCard
                    color: Theme.floating
                    border.width: Theme.hairline
                    border.color: Theme.glassEdge
                }
                contentItem: Column {
                    ActionRow { width: parent.width; title: qsTr("Project page"); trailingIcon: "external-link"; last: !mp.tookOver }
                    ActionRow { visible: mp.tookOver; width: parent.width; title: qsTr("Put your own copy back"); trailingIcon: ""; last: true }
                }
            }
        }
    }

    // ---- what needs you -----------------------------------------------------------------------
    AttentionCard {
        visible: mp.st.state === "error"
        module: null
        tone: "danger"
        title: qsTr("%1 stopped working").arg(mp.mod.name)
        body: qsTr("It ran into an error. Try again turns it off and back on. If it keeps happening, the error helps a bug report.")
        detail: mp.st.detail || ""
        Button { text: qsTr("Try again"); iconName: "refresh-cw"; onClicked: Store.setEnabled(mp.moduleId, true) }
        Button { kind: "plain"; text: qsTr("Copy error"); iconName: "copy" }
    }
    AttentionCard {
        visible: mp.st.state === "needs-relogin"
        tone: "warning"
        iconName: "log-out"
        title: qsTr("Log out to finish loading %1").arg(mp.mod.name)
        body: qsTr("GNOME finishes loading it the next time you log in. Until then, some of it may not show.")
        Button { text: qsTr("Log out…"); iconName: "log-out" }
    }
    AttentionCard {
        visible: mp.st.state === "outdated"
        tone: "warning"
        title: qsTr("%1 needs an update").arg(mp.mod.name)
        body: qsTr("This version doesn’t support GNOME %1 yet. An Elite update brings one that does.").arg(Store.gnomeVersion)
        Button { text: qsTr("See updates"); onClicked: mp.navigate("updates") }
    }
    AttentionCard {
        visible: mp.st.state === "off"
        tone: "info"
        iconName: "info"
        title: qsTr("%1 is off").arg(mp.mod.name)
        body: qsTr("Its settings are kept, so it comes back just as you left it.")
        Button { kind: "primary"; text: qsTr("Turn on"); onClicked: Store.setEnabled(mp.moduleId, true) }
    }

    // ---- preview ------------------------------------------------------------------------------
    Loader {
        width: parent.width
        active: ["fedora-glass", "dash-to-panel", "trayicons", "wheelguard"].indexOf(mp.moduleId) >= 0
        visible: active
        sourceComponent: mp.moduleId === "fedora-glass" ? fg : mp.moduleId === "dash-to-panel" ? dtp
                       : mp.moduleId === "trayicons" ? tray : wg
        Component { id: fg; StageFedoraGlass { width: parent ? parent.width : 600; wallpaper: mp.wallpaper } }
        Component { id: dtp; StageDashToPanel { width: parent ? parent.width : 600; wallpaper: mp.wallpaper } }
        Component { id: tray; StageTrayIcons { width: parent ? parent.width : 600; wallpaper: mp.wallpaper } }
        Component { id: wg; StageWheelguard { width: parent ? parent.width : 600 } }
    }

    // ---- settings -----------------------------------------------------------------------------
    Repeater {
        model: mp.mod.sections.filter(function(s) { return s.curated })
        Section {
            id: sec
            required property var modelData
            width: parent.width
            title: modelData.title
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
