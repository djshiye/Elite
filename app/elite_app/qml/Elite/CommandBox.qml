import QtQuick

// A command to run in a terminal, in monospace, with a Copy button that confirms.
Rectangle {
    id: box
    property string command: ""
    property bool copied: false
    width: parent ? parent.width : 320
    height: Theme.controlHeight + 8
    radius: Theme.radiusControl
    color: Theme.sunken
    border.width: Theme.hairline
    border.color: Theme.edge
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Command: %1").arg(command)

    TextEdit { id: clip; visible: false }
    function copy() {
        clip.text = command
        clip.selectAll()
        clip.copy()
        copied = true
        resetTimer.restart()
    }
    Timer { id: resetTimer; interval: 1800; onTriggered: box.copied = false }

    Text {
        anchors.left: parent.left
        anchors.leftMargin: Theme.s3
        anchors.right: copyButton.left
        anchors.rightMargin: Theme.s2
        anchors.verticalCenter: parent.verticalCenter
        text: box.command
        font.family: "monospace"
        font.pixelSize: Theme.bodySize
        color: Theme.fg
        elide: Text.ElideRight
        Accessible.ignored: true
    }
    Button {
        id: copyButton
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        kind: "plain"
        iconName: box.copied ? "check" : "copy"
        text: box.copied ? qsTr("Copied") : qsTr("Copy")
        Accessible.name: box.copied ? qsTr("Copied") : qsTr("Copy the command %1").arg(box.command)
        onClicked: box.copy()
    }
}
