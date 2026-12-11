import QtQuick

// A strip that moves the window when dragged and maximizes or restores it on a double-click, as
// GNOME's header bars do. The move starts once the pointer has gone past the drag distance, never
// on the press itself: a move GNOME starts on the press takes the pointer away from the window,
// and when GNOME is busy it then swallows the double-click's second press (on the real-GNOME bench
// with every core busy, 10 of 25 double-clicks left the window maximized; GTK waits the same way).
// GNOME keeps the window under the point that was pressed, so the drag loses nothing.
MouseArea {
    id: area
    signal moveRequested()
    signal maximizeRequested()
    acceptedButtons: Qt.LeftButton
    property point pressedAt
    property bool moving: false
    onPressed: function(mouse) { pressedAt = Qt.point(mouse.x, mouse.y); moving = false }
    onPositionChanged: function(mouse) {
        if (moving || !pressed)
            return
        var d = Application.styleHints.startDragDistance
        if (Math.abs(mouse.x - pressedAt.x) >= d || Math.abs(mouse.y - pressedAt.y) >= d) {
            moving = true
            area.moveRequested()
        }
    }
    onReleased: moving = false
    onCanceled: moving = false
    onDoubleClicked: area.maximizeRequested()
}
