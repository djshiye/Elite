import QtQuick
import QtQuick.Shapes
import "glyphs.js" as Glyphs

// A module's icon: its glyph on a tile in its colour, continuous (squircle) corners.
// The module glyphs are one family; each echoes the project's own icon.
Item {
    id: tile
    property var module                       // {id, tile: [top, bottom]}
    property real size: 20
    property bool muted: false                // off or not installed: the tile goes grey
    readonly property var g: module ? Glyphs.modules[module.id] : null
    readonly property color topColor: muted || !module ? Theme.mutedTileTop : module.tile[0]
    readonly property color bottomColor: muted || !module ? Theme.mutedTileBottom : module.tile[1]
    readonly property color mid: Theme.mix(topColor, bottomColor, 0.55)
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    Accessible.ignored: true

    function squircle(w, h, r) {
        var s = 0.6, p = Math.min((1 + s) * r, Math.min(w, h) / 2)
        var arcM = 90 * (1 - s), rad = Math.PI / 180
        var arc = Math.sin(arcM / 2 * rad) * r * Math.SQRT2
        var alpha = (90 - arcM) / 2, p34 = r * Math.tan(alpha / 2 * rad)
        var beta = 45 * s, c = p34 * Math.cos(beta * rad), d = c * Math.tan(beta * rad)
        var b = (p - arc - c - d) / 3, a = 2 * b
        function f(v) { return v.toFixed(3) }
        return "M" + f(w - p) + " 0 c" + f(a) + " 0 " + f(a + b) + " 0 " + f(a + b + c) + " " + f(d)
            + " a" + f(r) + " " + f(r) + " 0 0 1 " + f(arc) + " " + f(arc)
            + " c" + f(d) + " " + f(c) + " " + f(d) + " " + f(b + c) + " " + f(d) + " " + f(a + b + c)
            + " L" + f(w) + " " + f(h - p)
            + " c0 " + f(a) + " 0 " + f(a + b) + " " + f(-d) + " " + f(a + b + c)
            + " a" + f(r) + " " + f(r) + " 0 0 1 " + f(-arc) + " " + f(arc)
            + " c" + f(-c) + " " + f(d) + " " + f(-(b + c)) + " " + f(d) + " " + f(-(a + b + c)) + " " + f(d)
            + " L" + f(p) + " " + f(h)
            + " c" + f(-a) + " 0 " + f(-(a + b)) + " 0 " + f(-(a + b + c)) + " " + f(-d)
            + " a" + f(r) + " " + f(r) + " 0 0 1 " + f(-arc) + " " + f(-arc)
            + " c" + f(-d) + " " + f(-c) + " " + f(-d) + " " + f(-(b + c)) + " " + f(-d) + " " + f(-(a + b + c))
            + " L0 " + f(p)
            + " c0 " + f(-a) + " 0 " + f(-(a + b)) + " " + f(d) + " " + f(-(a + b + c))
            + " a" + f(r) + " " + f(r) + " 0 0 1 " + f(arc) + " " + f(-arc)
            + " c" + f(c) + " " + f(-d) + " " + f(b + c) + " " + f(-d) + " " + f(a + b + c) + " " + f(-d) + " Z"
    }

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: "transparent"
            fillGradient: LinearGradient {
                x1: 0; y1: 0; x2: 0; y2: tile.size
                GradientStop { position: 0; color: tile.topColor }
                GradientStop { position: 1; color: tile.bottomColor }
            }
            PathSvg { path: tile.squircle(tile.size, tile.size, tile.size * 0.235) }
        }
        // Hairline light on the top edge, as glass catches it.
        ShapePath {
            strokeColor: Qt.rgba(1, 1, 1, tile.size >= 32 ? 0.30 : 0.22)
            strokeWidth: tile.size >= 40 ? 1 : 0.75
            fillColor: "transparent"
            PathSvg { path: tile.squircle(tile.size, tile.size, tile.size * 0.235) }
        }
    }
    Item {
        id: glyph
        readonly property real gs: tile.size * 0.64
        x: (tile.size - gs) / 2
        y: (tile.size - gs) / 2
        width: gs
        height: gs
        Shape {
            width: 24
            height: 24
            scale: glyph.gs / 24
            transformOrigin: Item.TopLeft
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: "transparent"; fillColor: "white"; fillRule: ShapePath.OddEvenFill
                PathSvg { path: tile.g ? tile.g.white_evenodd : "" }
            }
            ShapePath {
                strokeColor: "transparent"; fillColor: "white"
                PathSvg { path: tile.g ? tile.g.white : "" }
            }
            ShapePath {
                strokeColor: "transparent"; fillColor: Qt.rgba(1, 1, 1, 0.62)
                PathSvg { path: tile.g ? tile.g.dim : "" }
            }
            ShapePath {
                strokeColor: Qt.rgba(1, 1, 1, 0.9); strokeWidth: 1.6; fillColor: "transparent"
                strokeStyle: ShapePath.DashLine; dashPattern: [1.44, 1.19]
                capStyle: ShapePath.FlatCap
                PathSvg { path: tile.g ? tile.g.white_dashed : "" }
            }
            ShapePath {
                strokeColor: tile.mid; strokeWidth: tile.g ? tile.g.tile_w : 1.4; fillColor: "transparent"
                capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                PathSvg { path: tile.g ? tile.g.tile_stroke : "" }
            }
        }
    }
}
