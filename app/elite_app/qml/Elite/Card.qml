import QtQuick

// A grouped surface on the content: solid, a hairline edge, and in light mode a soft
// contact shadow. Cheap: no blur, no layers.
Item {
    id: card
    default property alias content: inner.data
    property alias color: bg.color
    property real radius: Theme.radiusCard
    property bool raised: !Theme.dark
    implicitHeight: inner.childrenRect.height
    Rectangle {
        visible: card.raised && !Theme.highContrast
        anchors.fill: bg
        anchors.topMargin: 1
        anchors.bottomMargin: -1
        radius: card.radius
        color: Theme.cardShadow
    }
    Rectangle {
        id: bg
        anchors.fill: parent
        radius: card.radius
        color: Theme.card
        border.width: Theme.hairline
        border.color: Theme.edge
    }
    Item {
        id: inner
        anchors.fill: parent
    }
}
