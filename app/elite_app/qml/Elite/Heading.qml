import QtQuick

// A page's title. Not a Tab stop, but focus can be put here: when a page opens from inside the
// page area (the map, Your changes, See updates, All settings, Back), focus lands on its title,
// so a screen reader says where you are and the next Tab goes on from the top of the page.
// The ring shows only when the move came from the keyboard.
Label {
    id: heading
    property bool ring: false
    onActiveFocusChanged: if (!activeFocus) ring = false
    // Tab goes on from here, as if the title were a stop (Qt would start over from the top).
    Keys.onTabPressed: function(e) { var n = heading.nextItemInFocusChain(true); if (n) n.forceActiveFocus(Qt.TabFocusReason); else e.accepted = false }
    Keys.onBacktabPressed: function(e) { var n = heading.nextItemInFocusChain(false); if (n) n.forceActiveFocus(Qt.BacktabFocusReason); else e.accepted = false }
    Accessible.role: Accessible.Heading
    Accessible.name: text
    Accessible.focusable: true
    FocusRing {
        target: null
        x: -8; y: -2
        width: Math.min(heading.contentWidth, heading.width) + 16
        height: heading.height + 4
        radius: Theme.radiusControl + 2
        shown: heading.activeFocus && heading.ring
    }
}
