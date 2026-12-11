import QtQuick
import QtQuick.Effects

// An app's icon. The real one comes from the person's icon theme through the host's locked-down
// image provider (image://icon/<name>, names only; see tools/theme_icons.py). When there is
// no host (design renders) or the theme lacks the name, a stand-in tile with a glyph is drawn, so
// nothing ever shows a broken image. tint: "original", "symbolic" (one colour) or "desaturate".
Item {
    id: ai
    property string iconName: ""
    property var standIn: null            // [tile colour, glyph] for when the theme has no icon
    property real size: 24
    property string tint: "original"
    property color glyphColor: "#ffffff"
    property color tintColor: "#f4f5f9"
    property bool tile: true              // draw the stand-in's coloured tile
    property real symbolicScale: 1        // symbolic icons beside tiles: drawn smaller, like the glyphs
    readonly property url real: Store.iconSource(iconName)
    // Store.iconSource returns "" when the theme lacks the name; an image that still fails to load
    // falls back to the stand-in too.
    readonly property bool isReal: String(real) !== "" && img.status !== Image.Error
    // Symbolic icons are drawn in the colour of the text around them, as GNOME draws them.
    readonly property bool symbolic: /-symbolic$/.test(iconName)
    readonly property string effTint: symbolic && tint === "original" ? "symbolic" : tint
    implicitWidth: size
    implicitHeight: size

    Image {
        id: img
        readonly property real side: ai.symbolic ? ai.size * ai.symbolicScale : ai.size
        visible: ai.isReal
        anchors.centerIn: parent
        width: side; height: side
        source: ai.real
        sourceSize: Qt.size(Math.ceil(side * Theme.dpr), Math.ceil(side * Theme.dpr))
        fillMode: Image.PreserveAspectFit
        smooth: true
        asynchronous: false
        layer.enabled: visible && ai.effTint !== "original"
        layer.effect: MultiEffect {
            saturation: ai.effTint === "desaturate" ? -1 : 0
            // symbolic: lift to white, then tint (works for light and dark tint colours)
            brightness: ai.effTint === "symbolic" ? 1 : 0
            colorization: ai.effTint === "symbolic" ? 1 : 0
            colorizationColor: ai.tintColor
        }
    }
    Rectangle {
        visible: !ai.isReal && ai.tile && ai.tint === "original"
        anchors.fill: parent
        radius: ai.size * 0.28
        color: ai.standIn ? ai.standIn[0] : "#888888"
    }
    Icon {
        visible: !ai.isReal
        anchors.centerIn: parent
        name: ai.standIn ? ai.standIn[1] : "circle-dot"
        size: ai.tile && ai.tint === "original" ? ai.size * 0.62 : ai.size * 0.85
        weight: 2.2
        color: ai.tint === "desaturate" ? "#c9cbd1" : ai.glyphColor
    }
}
