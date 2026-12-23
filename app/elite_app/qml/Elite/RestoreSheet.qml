import QtQuick

// "Restore points": your settings as Elite kept them before each update, newest first. Go back opens
// the same sheet as loading a setup: it says what will change before anything does, and Undo puts it
// back. Settings and on or off only; older versions of modules don't come back.
Sheet {
    id: sheet
    objectName: "restoreSheet"
    title: qsTr("Restore points")
    subtitle: Theme.tidy(qsTr("Elite keeps your settings before each update, so you can go back to how things were. Module versions stay as they are."))
    maxWidth: 560
    readonly property var points: Store.restorePoints
    description: [subtitle].concat(points.length ? [] : [empty.text]).join(" ")
    says: false                                  // a point saved now says so itself
    signal picked(string name)
    firstFocus: points.length ? null : doneButton
    onAboutToShow: Store.refreshRestorePoints()

    function line(p) {
        var parts = [p.when, p.changed === 0 ? qsTr("all at Elite’s defaults") : Store.plural(qsTr("%1 setting(s) of your own"), p.changed).arg(p.changed)]
        return parts.filter(function(s) { return s !== "" }).join(" · ")
    }
    Label {
        id: empty
        visible: sheet.points.length === 0
        width: parent.width
        text: Theme.tidy(qsTr("There are none yet. Elite makes the first one at your next login."))
    }
    Card {
        objectName: "restoreList"
        visible: sheet.points.length > 0
        width: parent.width
        height: list.height
        Column {
            id: list
            width: parent.width
            Repeater {
                model: sheet.points
                Item {
                    id: r
                    required property var modelData
                    required property int index
                    width: list.width
                    height: Math.max(60, texts.implicitHeight + 2 * Theme.s3, back.height + 2 * Theme.s3)
                    Accessible.role: Accessible.Grouping
                    Accessible.name: modelData.title + ", " + sheet.line(modelData)
                    Icon {
                        id: clock
                        x: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        name: "history"
                        size: 20
                        color: Theme.fgDim
                    }
                    Column {
                        id: texts
                        anchors.left: clock.right
                        anchors.leftMargin: Theme.s3
                        anchors.right: back.left
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        Label { text: r.modelData.title; width: parent.width; Accessible.ignored: true }
                        Label { text: sheet.line(r.modelData); width: parent.width; role: "caption"; dim: true; tabular: true; Accessible.ignored: true }
                    }
                    Button {
                        id: back
                        objectName: "goBack-" + r.index
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.s4
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("Go back…")
                        Accessible.name: qsTr("Go back to “%1”, %2").arg(r.modelData.title).arg(r.modelData.when)
                        onClicked: sheet.picked(r.modelData.name)
                    }
                    Rectangle {
                        visible: r.index < sheet.points.length - 1
                        anchors.bottom: parent.bottom
                        x: Theme.s4 + 20 + Theme.s3
                        width: parent.width - x
                        height: Theme.hairline
                        color: Theme.divider
                    }
                }
            }
        }
    }
    Label {
        visible: sheet.points.length > 0
        width: parent.width
        role: "caption"
        dim: true
        text: Theme.tidy(qsTr("Elite shows what will change before it changes anything. The ten newest are kept, on this computer only."))
    }

    footerLeft: [
        Button { objectName: "restoreSaveNow"; kind: "plain"; iconName: "plus"; text: qsTr("Save one now"); onClicked: Store.saveRestorePoint() }
    ]
    footer: [
        Button { id: doneButton; objectName: "restoreDone"; kind: "primary"; text: qsTr("Done"); onClicked: sheet.close() }
    ]
}
