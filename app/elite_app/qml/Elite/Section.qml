import QtQuick

// A titled group of rows on one card, with dividers between rows.
Column {
    id: section
    property string title: ""
    property string description: ""
    property string footer: ""
    property bool prominent: false          // Overview blocks: a headline instead of a small heading
    default property alias rows: list.data
    spacing: Theme.s2
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    // Not a Tab stop; focus is put here when the last row of the section goes away.
    Heading {
        id: heading
        visible: section.title !== ""
        text: section.title
        role: section.prominent ? "headline" : "body"
        strong: true
        leftPadding: Theme.s1
        width: section.width
    }
    function focusTitle(byKeys) {
        if (!heading.visible) return false
        heading.ring = byKeys
        heading.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
        return true
    }
    Label {
        visible: section.description !== ""
        text: section.description
        dim: true
        role: "caption"
        leftPadding: Theme.s1
        width: section.width
    }
    Card {
        width: section.width
        height: list.height
        Column {
            id: list
            width: parent.width
        }
    }
    Label {
        visible: section.footer !== ""
        text: section.footer
        dim: true
        role: "caption"
        leftPadding: Theme.s1
        width: section.width
    }
}
