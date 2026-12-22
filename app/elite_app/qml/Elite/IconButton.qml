import QtQuick
import QtQuick.Templates as T

// An icon-only button: toolbars, the reset arrow on a row, the window buttons.
// The name says what it does (screen readers, tooltips).
T.Button {
    id: control
    property string iconName
    property color iconColor: Theme.fgDim
    property real iconSize: 16
    property bool round: false
    property bool bordered: false
    property string tip: text
    property string showState: ""
    readonly property bool isHover: hovered || showState === "hover"
    readonly property bool isDown: down || showState === "pressed"
    implicitWidth: Theme.controlHeight
    implicitHeight: Theme.controlHeight
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    display: T.AbstractButton.IconOnly
    Accessible.role: Accessible.Button
    Accessible.name: text

    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: control.iconName
            size: control.iconSize
            color: control.enabled ? (control.isHover || control.isDown ? Theme.fg : control.iconColor) : Theme.fgDisabled
        }
    }
    background: Rectangle {
        radius: control.round ? width / 2 : Theme.radiusControl
        color: control.isDown ? Theme.pressed : (control.isHover ? Theme.hover : (control.bordered ? Theme.card : "transparent"))
        border.width: control.bordered ? 1 : 0
        border.color: Theme.edge
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    FocusRing { target: control; controlRadius: control.round ? control.width / 2 : Theme.radiusControl }

    T.ToolTip {
        implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
        implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
        id: tt
        parent: control
        visible: control.hovered && control.tip !== "" && !control.down
        delay: 600
        text: control.tip
        y: control.height + 6
        x: (control.width - implicitWidth) / 2
        padding: 6
        leftPadding: 10
        rightPadding: 10
        contentItem: Text {
            text: tt.text
            textFormat: Text.PlainText
            font.family: Theme.fontFamily
            font.pixelSize: Theme.captionSize
            color: Theme.fg
        }
        background: Rectangle {
            radius: Theme.radiusControl
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
        }
    }
}
