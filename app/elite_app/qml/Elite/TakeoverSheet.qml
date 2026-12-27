import QtQuick

// "Extensions you already had": what Elite took over when it started, with a way to put any
// of them back. Settings and on/off choices came along; the copies are kept in a backup folder, but for those
// whose work another module does now: they are deleted once it runs, and the rows then only say where the work went.
Sheet {
    id: sheet
    readonly property string into: Store.takeoverInto
    title: into !== "" ? qsTr("Extensions %1 replaced").arg(into) : qsTr("Extensions you already had")
    subtitle: into !== "" ? Theme.tidy(qsTr("%1 does their work now, with your settings. What you had off stays off.").arg(into)) : Theme.tidy(qsTr("Elite took these over when it started, so you don’t have two of each. It kept your settings and whether each one was on."))
    description: rows.length ? subtitle : none.text
    maxWidth: 560
    readonly property int rev: Store.revision
    readonly property var rows: { rev; return Store.takeoverRows() }

    Label {
        id: none
        visible: sheet.rows.length === 0
        width: parent.width
        text: qsTr("Elite hasn’t taken over any of your extensions.")
    }
    Card {
        visible: sheet.rows.length > 0
        width: parent.width
        height: list.height
        Column {
            id: list
            width: parent.width
            Repeater {
                model: sheet.rows
                Item {
                    id: r
                    required property var modelData
                    required property int index
                    width: list.width
                    // Grows with its text: at large text sizes the version line takes two lines.
                    height: Math.max(60, texts.implicitHeight + 2 * Theme.s3, rb.height + 2 * Theme.s3)
                    Accessible.role: Accessible.Grouping
                    Accessible.name: modelData.name + ", " + (modelData.back || modelData.into ? copies.text
                        : qsTr("your copy %1, Elite’s %2").arg(modelData.yours).arg(modelData.elite))
                    ModuleIcon {
                        id: ri
                        x: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        module: Store.module(r.modelData.into || r.modelData.id)
                        size: 32
                    }
                    Column {
                        id: texts
                        anchors.left: ri.right
                        anchors.leftMargin: Theme.s3
                        anchors.right: rb.visible ? rb.left : parent.right
                        anchors.rightMargin: rb.visible ? Theme.s3 : Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        Label { text: r.modelData.name; width: parent.width }
                        Label {
                            id: copies
                            width: parent.width
                            role: "caption"
                            dim: true
                            tabular: true
                            text: r.modelData.back
                                ? (r.modelData.into ? qsTr("In use from your next login. %1 leaves its work to it.").arg(r.modelData.intoName)
                                                    : qsTr("Your copy %1 is in use. Elite’s is off.").arg(r.modelData.yours))
                                : (r.modelData.versions || qsTr("Your copy %1 · Elite’s %2").arg(r.modelData.yours).arg(r.modelData.elite))
                        }
                    }
                    Button {
                        id: rb
                        // A copy that can't come back (its saved folder is gone) offers nothing.
                        visible: r.modelData.back || r.modelData.canRestore
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        text: !r.modelData.back ? qsTr("Put back") : r.modelData.into ? qsTr("Use %1").arg(r.modelData.intoName) : qsTr("Use Elite’s")
                        Accessible.name: !r.modelData.back ? qsTr("Put back your copy of %1").arg(r.modelData.name)
                            : r.modelData.into ? qsTr("Use %1 instead of %2").arg(r.modelData.intoName).arg(r.modelData.name)
                            : qsTr("Use Elite’s copy of %1").arg(r.modelData.name)
                        // The folders move in the background; the outcome is said when it is known.
                        busy: Store.takeoverBusy.indexOf(r.modelData.id) >= 0
                        onClicked: {
                            if (busy) return
                            if (r.modelData.back) Store.useEliteCopy(r.modelData.id)
                            else Store.putBackOwnCopy(r.modelData.id)
                        }
                    }
                    Rectangle {
                        visible: r.index < sheet.rows.length - 1
                        anchors.bottom: parent.bottom
                        x: Theme.s4 + 32 + Theme.s3
                        width: parent.width - x
                        height: Theme.hairline
                        color: Theme.divider
                    }
                }
            }
        }
    }
    Label {
        visible: sheet.rows.length > 0
        width: parent.width
        role: "caption"
        dim: true
        text: !Store.takeoverSaved && sheet.into !== "" ? Theme.tidy(qsTr("The old ones are removed. If you miss one, extensions.gnome.org has it."))
            : sheet.into !== "" ? Theme.tidy(qsTr("Put back brings the old extension back, and %1 leaves that job to it. The others are removed once %1 has started.").arg(sheet.into))
            : Theme.tidy(qsTr("Put back swaps your copy in and turns off Elite’s. Saved copies opens the folder where Elite keeps them."))
    }
    TextEdit {   // where the saved copies are, selectable so it can be copied
        objectName: "backupFolderPath"
        visible: text !== "" && (sheet.into === "" || Store.takeoverSaved)
        width: parent.width
        readOnly: true
        selectByMouse: true
        activeFocusOnTab: false
        text: Store.backupFolder
        wrapMode: TextEdit.WrapAnywhere
        font.family: Theme.monoFamily
        font.pixelSize: Theme.captionSize
        color: Theme.fgDim
        selectionColor: Theme.selectionWash
        selectedTextColor: Theme.fg
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Saved copies are in %1").arg(text)
    }

    footerLeft: [
        Button { visible: sheet.into === "" || Store.takeoverSaved; kind: "plain"; text: qsTr("Saved copies"); iconName: "folder-open" ; onClicked: Store.openBackupFolder() }
    ]
    footer: [
        Button { kind: "primary"; text: qsTr("Done"); onClicked: sheet.close() }      // closing marks them seen
    ]
}
