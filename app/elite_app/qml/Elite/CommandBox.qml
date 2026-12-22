import QtQuick

// A command to run in a terminal, in monospace, with a Copy button that confirms. The box is as
// wide as its command, up to maxWidth; a longer command wraps. It is never cut off: people copy it
// or type it from what they see.
Rectangle {
    id: box
    property string command: ""
    property bool copied: false
    property real maxWidth: 520
    readonly property real chrome: Theme.s3 + Theme.s2 + copyButton.width + 4
    width: Math.min(maxWidth, Math.max(220, Math.ceil(measure.advanceWidth) + chrome + 2))
    height: Math.max(Theme.controlHeight + 8, cmd.implicitHeight + 2 * Theme.s2)
    radius: Theme.radiusControl
    color: Theme.sunken
    border.width: Theme.hairline
    border.color: Theme.edge
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Command: %1").arg(command)

    TextMetrics { id: measure; font: cmd.font; text: box.command }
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
        id: cmd
        anchors.left: parent.left
        anchors.leftMargin: Theme.s3
        anchors.right: copyButton.left
        anchors.rightMargin: Theme.s2
        anchors.verticalCenter: parent.verticalCenter
        text: box.command
        textFormat: Text.PlainText
        font.family: Theme.monoFamily
        font.pixelSize: Theme.bodySize
        color: Theme.fg
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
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
