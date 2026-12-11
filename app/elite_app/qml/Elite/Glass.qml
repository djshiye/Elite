import QtQuick
import QtQuick.Effects

// Fedora Glass's material, for preview stages only: the wallpaper behind it, blurred by the
// frost setting, a tint, a surface wash, and a rim of light. Static (no live blur under
// content): the blur runs once when a setting changes, on a small region.
Item {
    id: g
    property Item backdrop                 // the stage's wallpaper image
    property real r: 12
    property real frost: 0
    property color tint: "#8fa8c8"
    property real tintStrength: 0.04
    property real rim: 0.9
    property real vibrancy: 0.85
    property bool darkScheme: true
    property bool solid: false             // Fedora Glass off, or reduce transparency
    property bool topRadiusOnly: false
    property bool squareBottom: false

    ShaderEffectSource {
        id: behind
        sourceItem: g.backdrop
        sourceRect: Qt.rect(g.x, g.y, g.width, g.height)
        visible: false
    }
    Rectangle {
        id: gMask
        anchors.fill: parent
        radius: g.r
        bottomLeftRadius: g.squareBottom ? 0 : g.r
        bottomRightRadius: g.squareBottom ? 0 : g.r
        visible: false
        layer.enabled: true
    }
    MultiEffect {
        anchors.fill: parent
        source: behind
        visible: !g.solid && g.backdrop !== null
        autoPaddingEnabled: false
        // No frost, no blur passes: at blur 0 the five passes (each a render target) change no pixel,
        // and software rendering paid for them on the page's first draw.
        blurEnabled: g.frost > 0
        blur: Math.min(1, g.frost * 1.5)
        blurMax: 48
        saturation: (g.vibrancy - 0.5) * 0.5
        maskEnabled: true
        maskSource: gMask
        maskThresholdMin: 0.5
        maskSpreadAtMin: 1.0
    }
    Rectangle {   // surface wash: darker or lighter with the scheme, thicker with frost
        anchors.fill: parent
        radius: g.r
        bottomLeftRadius: g.squareBottom ? 0 : g.r
        bottomRightRadius: g.squareBottom ? 0 : g.r
        color: g.darkScheme ? "#1e2025" : "#f3f5f9"
        opacity: g.solid ? 0.96 : (g.darkScheme ? 0.26 + 0.40 * g.frost : 0.38 + 0.40 * g.frost)
    }
    Rectangle {   // tint
        anchors.fill: parent
        radius: g.r
        bottomLeftRadius: g.squareBottom ? 0 : g.r
        bottomRightRadius: g.squareBottom ? 0 : g.r
        color: g.tint
        opacity: g.solid ? 0 : g.tintStrength * 2
    }
    Rectangle {   // edge
        anchors.fill: parent
        radius: g.r
        bottomLeftRadius: g.squareBottom ? 0 : g.r
        bottomRightRadius: g.squareBottom ? 0 : g.r
        color: "transparent"
        border.width: Theme.hairline
        border.color: Qt.rgba(1, 1, 1, g.solid ? 0.10 : 0.10 + 0.16 * g.rim)
    }
    Rectangle {   // rim light along the top edge
        visible: !g.solid
        x: g.r * 0.6
        y: Theme.hairline
        width: parent.width - 2 * x
        height: Theme.hairline
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#00ffffff" }
            GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.75 * g.rim) }
            GradientStop { position: 1; color: "#00ffffff" }
        }
    }
}
