import QtQuick
import QtQuick.Templates as T

// Push button. kind: "primary" (accent fill, one per view), "secondary" (bordered),
// "plain" (accent text, no fill until hovered), "destructive" (red fill).
// busy shows a spinner in place of the icon and keeps the width.
T.Button {
    id: control
    property string kind: "secondary"
    property string iconName: ""
    property bool busy: false
    property bool trailingIcon: false
    property string showState: ""     // components sheet only: "hover", "pressed" or "focus"
    readonly property bool isHover: hovered || showState === "hover"
    readonly property bool isDown: down || showState === "pressed"
    readonly property bool filled: kind === "primary" || kind === "destructive"
    readonly property color fillColor: kind === "primary" ? Theme.accentFill
                                     : kind === "destructive" ? Theme.dangerFill
                                     : kind === "secondary" ? Theme.raisedFill : "transparent"
    readonly property color labelColor: !enabled ? Theme.fgDisabled
                                      : filled ? (kind === "primary" ? Theme.onAccent : Theme.onFill)
                                      : kind === "plain" ? Theme.accentText : Theme.fg

    implicitHeight: Theme.controlHeight
    implicitWidth: Math.max(implicitHeight, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: kind === "plain" ? Theme.s2 : Theme.s4
    rightPadding: leftPadding
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    font.weight: Theme.semibold
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.description: busy ? qsTr("Working") : ""

    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.centerIn: parent
            spacing: Theme.s2
            layoutDirection: control.trailingIcon ? Qt.RightToLeft : Qt.LeftToRight
            Item {
                width: (control.iconName || control.busy) ? Theme.bodySize + 2 : 0
                height: Theme.bodySize + 2
                anchors.verticalCenter: parent.verticalCenter
                visible: width > 0
                Icon {
                    anchors.centerIn: parent
                    name: control.iconName
                    size: Theme.bodySize + 2
                    color: control.labelColor
                    visible: !control.busy
                }
                Loader {   // made only while busy
                    anchors.centerIn: parent
                    active: control.busy
                    sourceComponent: Spinner { size: Theme.bodySize; color: control.labelColor }
                }
            }
            Text {
                text: control.text
                textFormat: Text.PlainText
                font: control.font
                color: control.labelColor
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    background: Rectangle {
        radius: Theme.radiusControl
        color: control.fillColor
        border.width: control.kind === "secondary" && (!Theme.dark || Theme.highContrast) ? 1 : 0
        border.color: Theme.raisedEdge
        opacity: control.enabled ? 1 : 0.55
        // Hover and press washes over the fill.
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            // Filled buttons lighten under the pointer and darken when pressed, so the two read apart.
            color: control.filled ? (control.isDown ? Theme.fillPressed : Theme.fillHover) : (control.isDown ? Theme.pressed : Theme.hover)
            opacity: control.isDown ? 1 : (control.isHover && control.enabled ? 1 : 0)
            Behavior on opacity { NumberAnimation { duration: Theme.fast } }
        }
        // Raised: a hairline of light on top of filled and bordered buttons.
        Rectangle {
            visible: control.kind !== "plain"
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
            height: Theme.hairline
            radius: 1
            color: control.filled ? Theme.fillLight : Theme.raisedLight
        }
        scale: control.isDown && !Theme.reduceMotion ? 0.98 : 1
        Behavior on scale { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
    }
    FocusRing { target: control; controlRadius: Theme.radiusControl }
}
