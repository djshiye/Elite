import QtQuick
import QtQuick.Templates as T

// A short note at the bottom of the window, with one action (Undo). Stays while hovered.
Rectangle {
    id: toast
    property string text: ""
    property string actionText: ""
    property bool warning: false             // a refusal or failure: a warning sign, not a check mark
    property bool shown: text !== ""
    property int timeout: 6000               // like GNOME's toasts; held while pointed at or focused
    signal action()
    signal dismissed()
    onTextChanged: if (text !== "") life.restart()
    HoverHandler { id: hover }
    Timer {
        id: life
        interval: toast.timeout
        running: toast.shown && !hover.hovered && !toast.activeFocus
        onTriggered: toast.dismissed()
    }
    width: Math.min(row.implicitWidth + 2 * Theme.s4, parent ? parent.width - 48 : 600)
    height: Theme.controlHeight + 16
    radius: height / 2
    color: Theme.floating
    border.width: Theme.hairline
    border.color: Theme.glassEdge
    opacity: shown ? 1 : 0
    y: shown ? 0 : 12
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Theme.base } }
    Behavior on y { enabled: !Theme.reduceMotion; SpringAnimation { spring: Theme.springStiffness; damping: Theme.springDamping } }
    Accessible.role: Accessible.AlertMessage
    Accessible.name: text
    Rectangle {   // rim light
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: parent.radius; rightMargin: parent.radius; topMargin: Theme.hairline }
        height: Theme.hairline
        color: Theme.rim
        opacity: 0.5
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: Theme.s3
        Icon {
            name: toast.warning ? "triangle-alert" : "circle-check"
            size: 18
            color: toast.warning ? Theme.warning : Theme.success
            anchors.verticalCenter: parent.verticalCenter
        }
        Label { text: toast.text; wrapMode: Text.NoWrap; anchors.verticalCenter: parent.verticalCenter }
        Button {
            visible: toast.actionText !== ""
            kind: "plain"
            text: toast.actionText
            anchors.verticalCenter: parent.verticalCenter
            onClicked: toast.action()
        }
        IconButton {
            iconName: "x"
            iconSize: 14
            width: 28; height: 28
            round: true
            text: qsTr("Close")
            anchors.verticalCenter: parent.verticalCenter
            onClicked: toast.dismissed()
        }
    }
}
