// SPDX-License-Identifier: Apache-2.0
// A labelled on/off pill, styled to match the rest of the window.
import QtQuick

FocusScope {
    id: toggle

    required property QtObject theme
    property string text: ""
    property bool checked: false
    signal toggled(bool checked)

    implicitWidth: row.implicitWidth
    implicitHeight: 28
    activeFocusOnTab: true

    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onToggleAction: toggle.toggled(!checked)
    Keys.onSpacePressed: toggle.toggled(!checked)
    Keys.onReturnPressed: toggle.toggled(!checked)

    Row {
        id: row
        spacing: 10
        anchors.verticalCenter: parent.verticalCenter

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: toggle.text
            color: toggle.theme.dim
            font.pixelSize: 13
        }
        Rectangle {
            width: 46
            height: 26
            radius: 13
            color: toggle.checked ? toggle.theme.accent : toggle.theme.track
            border.width: toggle.activeFocus ? 2 : 0
            border.color: toggle.theme.text
            Behavior on color { ColorAnimation { duration: toggle.theme.quick } }

            Rectangle {
                width: 20
                height: 20
                radius: 10
                y: 3
                x: toggle.checked ? parent.width - width - 3 : 3
                color: toggle.theme.handle
                Behavior on x { NumberAnimation { duration: toggle.theme.quick; easing.type: Easing.OutCubic } }
            }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: { toggle.forceActiveFocus(); toggle.toggled(!toggle.checked); } }
}
