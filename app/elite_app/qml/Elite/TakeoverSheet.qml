import QtQuick

// "Extensions you already had": what Elite took over when it started, with a way to put any
// of them back. Settings and on/off choices came along; the copies are kept in a backup folder.
Sheet {
    id: sheet
    title: qsTr("Extensions you already had")
    subtitle: Theme.tidy(qsTr("Elite took these over when it started, so you don’t have two of each. It kept your settings and whether each one was on."))
    maxWidth: 560
    readonly property int rev: Store.revision
    readonly property var rows: { rev; return Store.takeoverRows() }

    Card {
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
                    Accessible.name: modelData.name
                    ModuleIcon {
                        id: ri
                        x: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        module: Store.module(r.modelData.id)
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
                            width: parent.width
                            role: "caption"
                            dim: true
                            tabular: true
                            text: r.modelData.back
                                ? qsTr("Your copy %1 is in use. Elite’s is off.").arg(r.modelData.yours)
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
                        text: r.modelData.back ? qsTr("Use Elite’s") : qsTr("Put back")
                        Accessible.name: (r.modelData.back ? qsTr("Use Elite’s copy of %1") : qsTr("Put back your copy of %1")).arg(r.modelData.name)
                        onClicked: {
                            var back = r.modelData.back, name = r.modelData.name
                            var err = back ? Store.useEliteCopy(r.modelData.id) : Store.putBackOwnCopy(r.modelData.id)
                            if (!err)     // a failure is said by Store
                                Store.note(back ? qsTr("Elite’s copy of %1 is in use").arg(name) : qsTr("Your copy of %1 is back").arg(name), null)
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
        width: parent.width
        role: "caption"
        dim: true
        text: Theme.tidy(qsTr("Put back swaps your copy in and turns off Elite’s. Saved copies opens the folder where Elite keeps them."))
    }
    TextEdit {   // where the saved copies are, selectable so it can be copied
        objectName: "backupFolderPath"
        visible: text !== ""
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
        Button { kind: "plain"; text: qsTr("Saved copies"); iconName: "folder-open" ; onClicked: Store.openBackupFolder() }
    ]
    footer: [
        Button { kind: "primary"; text: qsTr("Done"); onClicked: { Store.markTakeoverSeen(); sheet.close() } }
    ]
}
