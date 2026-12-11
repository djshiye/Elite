import QtQuick
import QtQuick.Window
import QtQuick.Effects
import "Elite"

// The production shell: a frameless window that draws its own card, shadow and resize edges and
// hosts App. Start it with tools/run_window.py, which does what the app's launcher will do:
// - Wayland, with Qt's private QWaylandNativeInterface::setWindowMargins found: the call is made
//   before the first show, so the xdg window geometry is the card ("geometryCall"). GNOME then
//   tiles, snaps and maximizes the card itself, and Fedora Glass sees the card as the frame. The
//   input region is the card and its resize grip, so clicks on the shadow reach the window below.
// - Otherwise (XWayland, or the symbol is gone): the shadow is part of the window, as in
//   Wheelguard, and Fedora Glass finds the card through its CLIENT_CARDS entry.
// Maximized, full screen or tiled (Qt's tiling states, read by the launcher), the card fills the
// window: no margin, no shadow, square corners. The size is set once, by the launcher, to fit the
// screen; it is never bound to the margin, because from then on GNOME owns it.
// Numbers: shadow margin 20 px; card radius = Fedora Glass window_radius when its tokens exist
// (15 on Dino's desktop), else 16; resize edges in the shadow margin, reaching 4 px into the card.
Window {
    id: win
    title: "Elite"
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "transparent"

    property bool tiled: false               // set by the launcher (Qt's toplevelWindowTilingStates)
    property bool geometryCall: false        // set by the launcher: the window geometry is the card
    readonly property bool maximized: visibility === Window.Maximized || visibility === Window.FullScreen
    readonly property bool flat: maximized || tiled
    readonly property int shadowMargin: 20
    readonly property int margin: flat ? 0 : shadowMargin
    // A start value only. The launcher resizes it to fit the screen before the first show.
    width: 1220
    height: 820
    minimumWidth: 640 + 2 * margin           // the brief's smallest window: half of a 1280-wide screen
    minimumHeight: 520 + 2 * margin

    // Two soft layers, as on the renders: a wide ambient one and a tight contact one.
    RectangularShadow {
        anchors.fill: card
        visible: !win.flat
        radius: Theme.windowRadius
        offset.y: 10
        blur: 40
        color: Theme.dark ? "#8c000000" : "#40000000"
    }
    RectangularShadow {
        anchors.fill: card
        visible: !win.flat
        radius: Theme.windowRadius
        offset.y: 1
        blur: 3
        color: Theme.dark ? "#66000000" : "#26000000"
    }

    App {
        id: card
        objectName: "app"
        x: win.margin
        y: win.margin
        width: win.width - 2 * win.margin
        height: win.height - 2 * win.margin
        squareCorners: win.flat
        onMoveRequested: win.startSystemMove()
        onMaximizeRequested: win.visibility = win.maximized ? Window.Windowed : Window.Maximized
        onMinimizeRequested: win.showMinimized()
        onCloseRequested: win.close()
    }

    // Resize edges: in the shadow margin and 4 px into the card. Tiled, only 6 px inside the card
    // (GNOME resizes the shared edge of two tiles); maximized, none.
    component EdgeHandle: MouseArea {
        required property int edges
        visible: !win.maximized
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onPressed: win.startSystemResize(edges)
    }
    readonly property int edge: win.tiled ? 6 : win.margin
    readonly property int grip: edge + 4
    EdgeHandle { edges: Qt.TopEdge; x: win.grip; y: 0; width: win.width - 2 * win.grip; height: win.edge; cursorShape: Qt.SizeVerCursor }
    EdgeHandle { edges: Qt.BottomEdge; x: win.grip; y: win.height - height; width: win.width - 2 * win.grip; height: win.edge; cursorShape: Qt.SizeVerCursor }
    EdgeHandle { edges: Qt.LeftEdge; x: 0; y: win.grip; width: win.edge; height: win.height - 2 * win.grip; cursorShape: Qt.SizeHorCursor }
    EdgeHandle { edges: Qt.RightEdge; x: win.width - width; y: win.grip; width: win.edge; height: win.height - 2 * win.grip; cursorShape: Qt.SizeHorCursor }
    EdgeHandle { edges: Qt.TopEdge | Qt.LeftEdge; x: 0; y: 0; width: win.grip; height: win.grip; cursorShape: Qt.SizeFDiagCursor }
    EdgeHandle { edges: Qt.TopEdge | Qt.RightEdge; x: win.width - width; y: 0; width: win.grip; height: win.grip; cursorShape: Qt.SizeBDiagCursor }
    EdgeHandle { edges: Qt.BottomEdge | Qt.LeftEdge; x: 0; y: win.height - height; width: win.grip; height: win.grip; cursorShape: Qt.SizeBDiagCursor }
    EdgeHandle { edges: Qt.BottomEdge | Qt.RightEdge; x: win.width - width; y: win.height - height; width: win.grip; height: win.grip; cursorShape: Qt.SizeFDiagCursor }
}
