import QtQuick
import QtQuick.Templates as T

// A short note at the bottom of the window, with one action (Undo). Stays while hovered. A long one
// goes on over more lines: its buttons are always in the window.
Rectangle {
    id: toast
    property string text: ""
    property string said: ""                 // the text, kept until the toast has faded out
    property string actionText: ""
    property bool warning: false             // a refusal or failure: a warning sign, not a check mark
    property bool shown: text !== ""
    property int timeout: 6000               // like GNOME's toasts; held while pointed at or focused
    signal action()
    signal dismissed()
    onTextChanged: if (text !== "") { said = text; life.restart() }
    HoverHandler { id: hover }
    Timer {
        id: life
        interval: toast.timeout
        running: toast.shown && !hover.hovered && !toast.activeFocus
        onTriggered: toast.dismissed()
    }
    readonly property real room: Math.min(parent ? parent.width - 48 : 600, 720 * Math.max(1, Theme.textScale))
    width: Math.min(row.implicitWidth + 2 * Theme.s4, room)
    height: Math.max(Theme.controlHeight + 16, words.height + 2 * Theme.s3)
    radius: (Theme.controlHeight + 16) / 2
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
            id: sign
            name: toast.warning ? "triangle-alert" : "circle-check"
            size: 18
            color: toast.warning ? Theme.warning : Theme.success
            anchors.verticalCenter: parent.verticalCenter
        }
        Label {
            id: words
            objectName: "toastText"
            readonly property real others: sign.width + closer.width + 2 * row.spacing
                                           + (act.visible ? act.width + row.spacing : 0)
            width: Math.min(implicitWidth, Math.max(80, toast.room - 2 * Theme.s4 - others))
            text: toast.said
            maximumLineCount: 10
            elide: Text.ElideRight
            anchors.verticalCenter: parent.verticalCenter
        }
        Button {
            id: act
            objectName: "toastAction"
            visible: toast.actionText !== ""
            kind: "plain"
            text: toast.actionText
            anchors.verticalCenter: parent.verticalCenter
            onClicked: toast.action()
        }
        IconButton {
            id: closer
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
