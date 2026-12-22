import QtQuick

// One key of a shortcut, drawn as a key cap: a raised, slightly rounded label.
Rectangle {
    id: cap
    property string text
    implicitWidth: Math.max(implicitHeight, label.implicitWidth + 2 * Theme.s2)
    implicitHeight: Math.round(Theme.captionSize * 1.9)
    width: implicitWidth
    height: implicitHeight
    radius: 6
    color: Theme.keycap
    border.width: Theme.hairline
    border.color: Theme.keycapEdge
    Rectangle {   // the key's bottom lip
        z: -1
        anchors.fill: parent
        anchors.topMargin: 2
        anchors.bottomMargin: -2
        radius: parent.radius
        color: Theme.lip
    }
    Text {
        id: label
        anchors.centerIn: parent
        text: cap.text
        textFormat: Text.PlainText
        font.family: Theme.fontFamily
        font.pixelSize: Theme.captionSize
        font.weight: Theme.semibold
        color: Theme.fg
    }
    Accessible.ignored: true
}
