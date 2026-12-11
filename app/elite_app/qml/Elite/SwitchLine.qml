import QtQuick

// A line in a card: what it does on the left, a switch on the right. Focus goes to the switch.
FocusScope {
    id: line
    property string text
    property string caption: ""
    property bool checked: false
    property bool last: true
    signal toggled(bool checked)
    width: parent ? parent.width : 400
    height: Math.max(Theme.controlHeight, texts.height) + 2 * Theme.s3
    Column {
        id: texts
        x: Theme.s4
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - sw.width - 2 * Theme.s4 - Theme.s3
        spacing: 2
        Label { width: parent.width; text: line.text; wrapMode: Text.Wrap; Accessible.ignored: true }
        Label { width: parent.width; visible: text !== ""; text: line.caption; role: "caption"; dim: true; wrapMode: Text.Wrap; Accessible.ignored: true }
    }
    Switch {
        id: sw
        focus: true
        anchors.right: parent.right
        anchors.rightMargin: Theme.s4
        anchors.verticalCenter: parent.verticalCenter
        checked: line.checked
        accessibleName: line.text
        Accessible.description: line.caption
        onToggled: line.toggled(checked)
    }
    Rectangle {
        visible: !line.last
        anchors.bottom: parent.bottom
        x: Theme.s4
        width: parent.width - Theme.s4
        height: Theme.hairline
        color: Theme.divider
    }
}
