import QtQuick

// A module that was updated lately, or that you went back with: what happened, and the button that takes it
// back. The buttons move under the words where the two don't fit side by side.
Item {
    id: row
    property var module
    property bool last: false
    signal picked(bool newest, Item from, bool byKeys)
    readonly property var u: Store.undoOf(module.id)
    readonly property bool skipping: u.skipping === true
    readonly property string version: { Store.revision; return Store.installedVersion(module) }
    readonly property string updated: u.from ? qsTr("Updated from %1 %2").arg(u.from).arg(u.when) : qsTr("Updated %1").arg(u.when || "")
    readonly property string what: skipping ? Store.skippingText(module.id)
                                 : Store.waitsForLogin(module.id) ? updated + ". " + Store.startsText(module.id) : updated
    readonly property real textMin: Math.min(240 * Theme.textScale, width * 0.5)
    readonly property bool stacked: buttons.needs + textMin + 28 + Theme.s3 + 3 * Theme.s4 > width
    width: parent ? parent.width : 400
    height: (stacked ? texts.implicitHeight + Theme.s2 + buttons.height : Math.max(texts.implicitHeight, buttons.height)) + 2 * Theme.s3
    Accessible.role: Accessible.Grouping
    Accessible.name: module.name + (version ? ", " + Store.versionText(module) : "") + ", " + what
    ModuleIcon {
        id: icon
        module: row.module
        size: 28
        x: Theme.s4
        y: Theme.s3 + Math.round((texts.implicitHeight - height) / 2) + (row.stacked ? 0 : texts.y - Theme.s3)
    }
    Column {
        id: texts
        objectName: "words-" + row.module.id
        anchors.left: icon.right
        anchors.leftMargin: Theme.s3
        width: row.width - x - Theme.s4 - (row.stacked ? 0 : buttons.width + Theme.s4)
        y: row.stacked ? Theme.s3 : Math.round((row.height - implicitHeight) / 2)
        spacing: 2
        Label { text: row.module.name + (row.version ? " " + row.version : ""); width: parent.width; tabular: true; Accessible.ignored: true }
        Label { text: Theme.tidy(row.what); width: parent.width; role: "caption"; dim: true; tabular: true; Accessible.ignored: true }
    }
    Flow {
        id: buttons
        readonly property real needs: (logOut.visible ? logOut.implicitWidth + spacing : 0) + change.implicitWidth
        x: row.stacked ? texts.x : row.width - width - Theme.s4
        y: row.stacked ? texts.y + texts.implicitHeight + Theme.s2 : Math.round((row.height - height) / 2)
        width: row.stacked ? row.width - texts.x - Theme.s4 : needs
        spacing: Theme.s2
        Button {   // what you went back to starts at the next login
            id: logOut
            objectName: "logOut-" + row.module.id
            visible: row.skipping && Store.waitsForLogin(row.module.id)
            text: qsTr("Log out…")
            iconName: "log-out"
            Accessible.name: row.module.name + ": " + text
            onClicked: Store.logOut()
        }
        Button {
            id: change
            objectName: (row.skipping ? "useNewest-" : "goBack-") + row.module.id
            busy: Store.undoing(row.module.id, row.skipping)
            text: row.skipping ? Store.useNewestText(row.module.id) : Store.goBackText(row.module.id)
            Accessible.name: row.module.name + ": " + text
            onClicked: row.picked(row.skipping, this, visualFocus)
        }
    }
    Rectangle {
        visible: !row.last
        anchors.bottom: parent.bottom
        x: texts.x
        width: parent.width - x
        height: Theme.hairline
        color: Theme.divider
    }
}
