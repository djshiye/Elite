import QtQuick
import QtQuick.Effects

// A real glass pane: the part of `backdrop` lying under this item (and a margin
// around it, which the edge reflects) is captured, blurred, bent along a
// refracting bezel and tinted. Its content's colours bleed into the glass.
// `backdrop` must share this item's coordinate space (a sibling filling the
// parent), unless `sourceRect` is given explicitly.
Item {
    id: root

    property Item backdrop
    property rect sourceRect: Qt.rect(x - pad, y - pad, width + 2 * pad, height + 2 * pad)
    // px of backdrop around the pane that its edge can reflect
    property real pad: 24
    property real blurRadius: 0          // px
    property real brightness: 0          // -1..1, added after the blur
    property real saturation: 0          // -1..1
    property real radius: Theme.rM
    property color tint: "transparent"
    property color rim: Qt.rgba(1, 1, 1, 0.5)
    property color edge: Qt.rgba(1, 1, 1, 0.12)
    property real refraction: 0          // px the bezel bends the backdrop
    property real bezel: 12              // px
    property real magnify: 1
    property real fringe: 0
    property real depth: 0.35
    property real rimWidth: 1.2
    property real sheen: 0
    property real bleed: 0               // 0..1, how much the content's colours light up the glass
    // Draw the rim above the content (for panes whose content covers the body).
    property bool rimOnTop: false
    // The pointer light: where the pointer is, in this item's px, and 0..1 how far the
    // light turns towards it (0 keeps the room's light from the top left).
    property point pointer: Qt.point(0, 0)
    property real pointerK: 0
    property real pointerReach: 72       // px around the pointer where the rim catches more
    // Liquid motion: pressed, the glass gives under the pointer (see glass.frag touch()).
    property point pressAt: Qt.point(0, 0)  // px on this item
    property real press: 0               // 0..1
    property real liquid: 1              // how far it gives: 1 is the original feel
    property point pull: Qt.point(0, 0)  // px it is drawn out towards the pointer
    property real pressScale: 1          // px here per desktop px
    // Weather frost (the Weather frost card): 0..1 mist, 0..1 ice grown in from the edges, and
    // px here per desktop px so the ice is the desktop's size. Both 0 leave the glass as it is.
    property real frost: 0
    property real flakes: 0
    property real iceScale: pressScale
    // s, the ice's clock (PreviewDesktop.qml): its vapour drifts and its light moves.
    property real iceTime: 0
    // The desktop's look numbers (render/glass.py, as the extension gets them), for the
    // app's preview: the edge reflections' strength (the part's glare; below 0, rim's alpha
    // stands in), the line of light along the edge (below 0, from the reflections), the
    // lens (1: the panel's and menus', which grows with the glass; 0: an app window's;
    // -1: the app's own controls, as thick as `refraction`), the dark glass's smoke and
    // its ceiling on brightness (linear Y, 0 = off).
    property real glare: -1
    property real rimStrength: -1
    property real lensShare: -1
    property real haze: 0
    property real ceiling: 0
    // Desktop px: the size of the whole glass this item is a piece of (the edge close-up),
    // so the lens is as deep and wide as on that glass. 0 x 0: this item's own size.
    property size lensSize: Qt.size(0, 0)
    property bool live: true

    property color shadowColor: "transparent"
    property real shadowBlur: 24
    property real shadowY: 6

    default property alias content: contentLayer.data

    readonly property bool _blurred: blurRadius > 0.4

    RectangularShadow {
        anchors.fill: parent
        visible: root.shadowColor.a > 0.001
        radius: Math.min(root.radius, Math.min(width, height) / 2)
        blur: root.shadowBlur
        offset.y: root.shadowY
        spread: -2
        color: root.shadowColor
    }

    ShaderEffectSource {
        id: grab
        sourceItem: root.backdrop
        sourceRect: root.sourceRect
        width: root.width + 2 * root.pad
        height: root.height + 2 * root.pad
        live: root.live
        visible: false
        smooth: true
    }

    MultiEffect {
        id: blurred
        width: grab.width
        height: grab.height
        source: grab
        visible: root._blurred
        autoPaddingEnabled: false
        blurEnabled: root._blurred
        blurMax: 64
        blur: Math.min(1, root.blurRadius / 64)
        blurMultiplier: root.blurRadius > 64 ? (root.blurRadius - 64) / 64 : 0
        brightness: root.brightness
        saturation: root.saturation
    }

    ShaderEffectSource {
        id: blurredTex
        sourceItem: root._blurred ? blurred : null
        hideSource: true
        visible: false
        live: root.live
        smooth: true
    }

    // A blurred copy of the content: the light its icons and text cast.
    readonly property bool _bleeds: bleed > 0.01
    ShaderEffectSource {
        id: contentGrab
        sourceItem: root._bleeds ? contentLayer : null
        width: root.width
        height: root.height
        live: root.live
        visible: false
        smooth: true
    }
    MultiEffect {
        id: contentBlur
        width: root.width
        height: root.height
        source: contentGrab
        visible: false
        autoPaddingEnabled: false
        blurEnabled: true
        blurMax: 32
        blur: 1
    }
    ShaderEffectSource {
        id: contentTex
        sourceItem: root._bleeds ? contentBlur : null
        visible: false
        live: root.live
        smooth: true
    }

    component Pane: ShaderEffect {
        property var source: root._blurred ? blurredTex : grab
        property var content: root._bleeds ? contentTex : grab
        property real bleed: root._bleeds ? root.bleed : 0
        property real pad: root.pad
        property size size: Qt.size(width, height)
        property real radius: root.radius
        // The lens in desktop px (the shader scales it back by iceScale). Pressed, the slab
        // gives: a deeper bend, as glass.js refr_amt in motion.
        readonly property real k: Math.max(root.iceScale, 0.05)
        readonly property real deep: Math.min(root.liquid, 1) + 0.35 * Math.max(root.liquid - 1, 0)
        property real refr_h: root.bezel / k
        property real refr_amt: root.refraction / k * (1 + 0.3 * deep * root.press)
        property real lens_share: root.lensShare
        property real hl: root.glare
        property real rimK: root.rimStrength
        property real haze: root.haze
        property real ceil_y: root.ceiling
        property size lensHalf: Qt.size(root.lensSize.width / 2, root.lensSize.height / 2)
        property real magnify: root.magnify
        property real fringe: root.fringe
        property real depth: root.depth
        property real rimWidth: root.rimWidth
        property real sheen: root.sheen
        property color tint: root.tint
        property color rim: root.rim
        property color edge: root.edge
        property real mode: 0
        property point ptr: root.pointer
        property real ptrK: root.pointerK
        property real ptrReach: root.pointerReach
        property point pressAt: root.pressAt
        property real press: root.press
        property real liquid: root.liquid
        property point pull: root.pull
        property real pressScale: root.pressScale
        property real frost: root.frost
        property real flakes: root.flakes
        property real iceScale: root.iceScale
        property real iceTime: root.iceTime
        fragmentShader: Qt.resolvedUrl("shaders/glass.frag.qsb")
    }

    Pane {
        anchors.fill: parent
        mode: root.rimOnTop ? 1 : 0
    }

    // The light the content casts into the glass, under the content as on the desktop
    // (glass.js draws it below the theme's veil and the menu's own items), so an accent
    // button keeps its own colour.
    Loader {
        anchors.fill: parent
        active: !root.rimOnTop && root._bleeds
        sourceComponent: Pane { mode: 3 }
    }

    Item {
        id: contentLayer
        anchors.fill: parent
    }

    // Above the content: the edge, for panes whose content covers the body.
    Loader {
        anchors.fill: parent
        active: root.rimOnTop
        sourceComponent: Pane { mode: 2 }
    }
}
