import QtQuick
import QtQuick.Shapes
import "glyphs.js" as Glyphs

// A UI glyph (Lucide, ISC) drawn as a path, so it takes any colour and size crisply.
Item {
    id: icon
    property string name
    property color color: Theme.fg
    property real size: 16
    property real weight: 2            // stroke on the 24-unit grid; 2 = Lucide regular
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    // Decoration: no Accessible here at all (an ignored one is still an object a screen reader is told about).

    Shape {
        width: 24
        height: 24
        scale: icon.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: icon.weight
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: Glyphs.ui[icon.name] || "" }
        }
    }
}
