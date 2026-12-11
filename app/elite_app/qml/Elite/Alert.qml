import QtQuick
import QtQuick.Templates as T

// A small question before something that changes several settings at once.
T.Popup {
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
    id: alert
    property string title
    property string body
    property var module: null
    property string confirmText: qsTr("Reset")
    property bool destructive: true
    signal confirmed()
    property Item host: T.Overlay.overlay
    parent: host
    modal: true
    dim: true
    focus: true
    anchors.centerIn: parent
    width: Math.min(360 * Math.max(1, Theme.textScale * 0.9), parent ? parent.width - 48 : 360)
    padding: Theme.s6
    closePolicy: T.Popup.CloseOnEscape
    onOpened: cancelButton.forceActiveFocus()

    T.Overlay.modal: Item {}
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.base }
        NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.94; to: 1; duration: Theme.slow; easing.type: Easing.OutBack; easing.overshoot: 0.8 }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
    background: Item {
        Rectangle { anchors.fill: parent; anchors.topMargin: 6; anchors.bottomMargin: -14; radius: Theme.radiusSheet + 4; color: Theme.dropShadow }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
        }
    }
    contentItem: Column {
        Accessible.role: Accessible.AlertMessage
        Accessible.name: alert.title
        Accessible.description: alert.body
        spacing: Theme.s4
        ModuleIcon { module: alert.module; size: 48; visible: alert.module !== null; anchors.horizontalCenter: parent.horizontalCenter }
        Column {
            width: parent.width
            spacing: Theme.s1
            Label { text: alert.title; role: "headline"; width: parent.width; horizontalAlignment: Text.AlignHCenter }
            Label { text: alert.body; dim: true; width: parent.width; horizontalAlignment: Text.AlignHCenter }
        }
        Row {
            width: parent.width
            spacing: Theme.s2
            Button { id: cancelButton; text: qsTr("Cancel"); width: (parent.width - Theme.s2) / 2; onClicked: alert.close() }
            Button {
                text: alert.confirmText
                kind: alert.destructive ? "destructive" : "primary"
                width: (parent.width - Theme.s2) / 2
                onClicked: { alert.confirmed(); alert.close() }
            }
        }
    }
}
