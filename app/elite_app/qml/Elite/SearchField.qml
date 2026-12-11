import QtQuick
import QtQuick.Templates as T

// Search: a capsule with the glass's own wash, a placeholder that still reads at 4.5:1,
// and a clear button once there is text. Escape clears.
T.TextField {
    id: control
    property bool onChrome: true
    property string hint: ""                 // the hint and the field's name (see Placeholder)
    implicitHeight: Theme.controlHeight
    implicitWidth: 220
    leftPadding: 34
    rightPadding: text.length ? 32 : 12
    verticalAlignment: TextInput.AlignVCenter
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    color: Theme.fg
    placeholderTextColor: onChrome ? Theme.fgDimOnChrome : Theme.fgDim
    selectionColor: Theme.selectionWash
    selectedTextColor: Theme.fg
    hoverEnabled: true
    Accessible.role: Accessible.EditableText
    Accessible.name: hint
    Keys.onEscapePressed: text = ""
    Placeholder { hint: control.hint }

    background: Rectangle {
        radius: height / 2
        color: control.onChrome ? Theme.fieldOnChrome : Theme.card
        border.width: control.activeFocus ? 0 : Theme.hairline
        border.color: control.onChrome ? Theme.controlEdgeOnChrome : Theme.controlEdge
        Icon {
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            name: "search"
            size: 15
            color: control.onChrome ? Theme.fgDimOnChrome : Theme.fgDim
        }
    }
    T.Button {
        id: clear
        visible: control.text.length > 0
        anchors.right: parent.right
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        width: 20
        height: 20
        focusPolicy: Qt.NoFocus
        text: qsTr("Clear search")
        Accessible.name: text
        onClicked: control.text = ""
        background: Rectangle { radius: 10; color: Theme.alpha(Theme.fg, clear.hovered ? 0.5 : 0.35) }
        contentItem: Item { Icon { anchors.centerIn: parent; name: "x"; size: 12; weight: 3; color: Theme.canvas } }
    }
    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        visible: control.activeFocus
    }
}
