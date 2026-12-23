import QtQuick

// A module's state in words, with a glyph so it never relies on colour alone.
// Quiet when all is well ("On"), coloured only when something needs you.
Row {
    id: line
    property string status: "on"       // on, off, error, outdated, not-installed, needs-relogin, unknown, own-copy, checking
    property bool compact: false       // sidebar: say nothing when on
    property bool onCard: true
    spacing: Theme.s1 + 2
    readonly property var info: ({
        "on": { text: qsTr("On"), icon: "", color: Theme.fgDim },
        "off": { text: qsTr("Off"), icon: "", color: Theme.fgDim },
        "error": { text: qsTr("Needs attention"), icon: "circle-alert", color: Theme.danger },
        "outdated": { text: qsTr("Needs an update"), icon: "triangle-alert", color: Theme.warning },
        "needs-relogin": { text: qsTr("Log out to finish"), icon: "log-out", color: Theme.warning },
        "not-installed": { text: qsTr("Not installed"), icon: "", color: Theme.fgDim },
        "unknown": { text: qsTr("Unknown"), icon: "", color: Theme.fgDim },
        "checking": { text: qsTr("Checking…"), icon: "", color: Theme.fgDim },      // not known yet, on a slow start
        "own-copy": { text: qsTr("Your own copy"), icon: "info", color: Theme.fgDim }
    })
    readonly property var cur: info[status] || info.unknown
    visible: !(compact && status === "on")
    Accessible.role: Accessible.StaticText
    Accessible.name: cur.text
    Icon {
        visible: line.cur.icon !== ""
        name: line.cur.icon
        size: Theme.captionSize + 2
        color: line.cur.color
        weight: 2.2
        anchors.verticalCenter: parent.verticalCenter
    }
    Label {
        text: line.cur.text
        role: "caption"
        strong: line.status === "error" || line.status === "outdated" || line.status === "needs-relogin"
        color: line.cur.color
        wrapMode: Text.NoWrap
        anchors.verticalCenter: parent.verticalCenter
        Accessible.ignored: true            // the line itself carries the words
    }
}
