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

    Label {
        visible: section.title !== ""
        text: section.title
        role: section.prominent ? "headline" : "body"
        strong: true
        leftPadding: Theme.s1
        width: section.width
        Accessible.role: Accessible.Heading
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
