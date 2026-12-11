import QtQuick
import QtQuick.Templates as T

// A row that does one thing when activated (opens a page, a window, a link).
T.ItemDelegate {
    id: row
    property string title: text
    property string subtitle: ""
    property string iconName: ""
    property var module: null                 // a module's tile in place of the icon
    property string trailingIcon: "chevron-right"
    property string value: ""
    property bool last: false
    width: parent ? parent.width : implicitWidth
    implicitHeight: Math.max(Theme.controlHeight + 16, col.implicitHeight + 24)
    leftPadding: Theme.s4
    rightPadding: Theme.s4
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: title
    Accessible.description: subtitle

    contentItem: Item {
        Icon {
            id: leadIcon
            visible: row.iconName !== "" && !row.module
            name: row.iconName
            size: 18
            color: Theme.fgDim
            anchors.verticalCenter: parent.verticalCenter
        }
        ModuleIcon {
            id: leadTile
            visible: !!row.module
            module: row.module
            size: 28
            anchors.verticalCenter: parent.verticalCenter
        }
        readonly property Item lead: leadTile.visible ? leadTile : leadIcon
        Column {
            id: col
            anchors.left: parent.lead.visible ? parent.lead.right : parent.left
            anchors.leftMargin: parent.lead.visible ? Theme.s3 : 0
            anchors.right: trail.left
            anchors.rightMargin: Theme.s3
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Label { text: row.title; width: parent.width }
            Label { text: row.subtitle; role: "caption"; dim: true; visible: text !== ""; width: parent.width }
        }
        Row {
            id: trail
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.s2
            Label { text: row.value; dim: true; visible: text !== ""; wrapMode: Text.NoWrap; tabular: true; anchors.verticalCenter: parent.verticalCenter }
            Icon { name: row.trailingIcon; size: 16; color: Theme.fgDim; visible: row.trailingIcon !== ""; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    background: Rectangle {
        color: row.down ? Theme.pressed : (row.hovered ? Theme.hover : "transparent")
        radius: Theme.radiusCard
        Rectangle {
            visible: !row.last
            anchors.bottom: parent.bottom
            x: Theme.s4
            width: parent.width - Theme.s4
            height: Theme.hairline
            color: Theme.divider
        }
    }
    FocusRing { target: row; controlRadius: Theme.radiusCard - 4; anchors.margins: 2 }
}
