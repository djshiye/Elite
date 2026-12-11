import QtQuick
import QtQuick.Templates as T

// A modal sheet over the window: a solid surface (nothing is blurred inside the window),
// the glass edge, rim light and a deep shadow, over a dimmed window. Escape closes it.
T.Popup {
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
    id: sheet
    property string title
    property string subtitle: ""
    default property alias body: bodyCol.data
    property alias footer: footerRow.data
    property alias footerLeft: footerLeftRow.data
    property Item host: T.Overlay.overlay
    property real maxWidth: 520
    parent: host
    modal: true
    dim: true
    focus: true
    anchors.centerIn: parent
    width: Math.min(maxWidth, parent ? parent.width - 2 * Theme.s6 : maxWidth)
    height: Math.min(implicitHeight, parent ? parent.height - 2 * Theme.s6 : implicitHeight)
    padding: Theme.s6
    closePolicy: T.Popup.CloseOnEscape

    // The window dims itself (rounded to the window); the overlay only blocks input.
    T.Overlay.modal: Item {}
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.base }
        NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.96; to: 1; duration: Theme.slow; easing.type: Easing.OutBack; easing.overshoot: 0.6 }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast }
        NumberAnimation { property: "scale"; to: Theme.reduceMotion ? 1 : 0.98; duration: Theme.fast }
    }
    background: Item {
        Rectangle {   // shadow, two cheap layers
            anchors.fill: parent
            anchors.margins: -1
            anchors.topMargin: 6
            anchors.bottomMargin: -14
            radius: Theme.radiusSheet + 4
            color: Theme.dropShadow
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
            Rectangle {
                anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: Theme.radiusSheet; rightMargin: Theme.radiusSheet; topMargin: Theme.hairline }
                height: Theme.hairline
                color: Theme.rim
                opacity: 0.6
            }
        }
    }
    contentItem: Flickable {
        Accessible.role: Accessible.Dialog
        Accessible.name: sheet.title
        implicitHeight: col.implicitHeight
        contentWidth: width
        contentHeight: col.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: sheet.availableWidth
            spacing: Theme.s5
            Column {
                width: parent.width
                spacing: Theme.s1
                Label { text: sheet.title; role: "headline"; width: parent.width; Accessible.role: Accessible.Heading }
                Label { text: sheet.subtitle; dim: true; width: parent.width; visible: text !== "" }
            }
            Column { id: bodyCol; width: parent.width; spacing: Theme.s4 }
            Item {
                width: parent.width
                height: Math.max(footerRow.height, footerLeftRow.height)
                Row { id: footerLeftRow; anchors.left: parent.left; spacing: Theme.s2 }
                Row { id: footerRow; anchors.right: parent.right; spacing: Theme.s2 }
            }
        }
    }
}
