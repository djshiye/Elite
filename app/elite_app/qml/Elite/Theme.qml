pragma Singleton
import QtQuick

// Elite's design tokens. One place for colour, type, spacing, radii, depth and motion.
//
// Colour comes from Fedora Glass's tokens (~/.config/liquid-glass/tokens.json) when Fedora
// Glass is in use, so Elite matches the rest of the desktop; otherwise from the built-in
// palette below, which is the same neutral palette Fedora Glass uses at frost 0.
// Every text colour is checked against the surface it sits on and nudged until it reads
// at 4.5:1 (WCAG AA); every control colour at 3:1.
QtObject {
    id: theme

    // ---- inputs (set by the app from GNOME and Fedora Glass) -----------------------------
    property bool dark: true
    property var tokens: null                 // Fedora Glass tokens object, or null
    property bool glass: true                 // something blurs the desktop behind the window
    property bool reduceTransparency: false
    property bool highContrast: false
    property bool reduceMotion: false
    property string accentName: "blue"        // org.freedesktop.appearance accent-color, as a GNOME name
    property real textScale: 1.0              // org.gnome.desktop.interface text-scaling-factor
    property real dpr: 1.0                    // device pixels per logical pixel (125% is 1.25)
    // One device pixel. Dividers, borders and rim lights use it, so at 125% they are one pixel
    // everywhere instead of alternating between one and two.
    readonly property real hairline: 1 / Math.max(1, dpr)
    // Popups stay inside the window's card: never on its shadow or the desktop around it.
    // Left, top, right and bottom insets from the window's edges, set by App.
    property rect popupInsets: Qt.rect(8, 8, 8, 8)
    // Where a drop-down opens, relative to its button: below it when it fits, otherwise on the
    // side with more room. Called as it opens, so a scrolled page is taken into account.
    function dropY(anchor, h, gap, winH) {
        var p = anchor.mapToItem(null, 0, 0)
        var below = winH - popupInsets.height - (p.y + anchor.height + gap)
        var above = p.y - popupInsets.y - gap
        return (h <= below || below >= above) ? anchor.height + gap : -Math.min(h, above) - gap
    }
    property string fontFamily: _pickFont()
    // Values written as code (the structured-setting editor's text view): GNOME's own monospace.
    readonly property string monoFamily: {
        var f = Qt.fontFamilies()
        return f.indexOf("Adwaita Mono") >= 0 ? "Adwaita Mono" : f.indexOf("DejaVu Sans Mono") >= 0 ? "DejaVu Sans Mono" : "monospace"
    }

    readonly property var gnomeAccents: ({
        blue: "#3584e4", teal: "#2190a4", green: "#3a944a", yellow: "#c88800", orange: "#ed5b00",
        red: "#e62d42", pink: "#d56199", purple: "#9141ac", slate: "#6f8396"
    })

    function _pickFont() {
        var fams = Qt.fontFamilies()
        if (fams.indexOf("Adwaita Sans") >= 0) return "Adwaita Sans"
        if (fams.indexOf("Inter") >= 0) return "Inter"
        return Qt.application.font.family
    }

    // ---- colour maths ---------------------------------------------------------------------
    function _hex(c) { return Qt.color(c) }
    function _lin(v) { return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
    function luminance(c) {
        c = _hex(c)
        return 0.2126 * _lin(c.r) + 0.7152 * _lin(c.g) + 0.0722 * _lin(c.b)
    }
    function contrast(a, b) {
        var la = luminance(a), lb = luminance(b)
        return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05)
    }
    // a over b, alpha of a
    function over(a, b) {
        a = _hex(a); b = _hex(b)
        var t = a.a
        return Qt.rgba(a.r * t + b.r * (1 - t), a.g * t + b.g * (1 - t), a.b * t + b.b * (1 - t), 1)
    }
    function mix(a, b, t) {
        a = _hex(a); b = _hex(b)
        return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t)
    }
    function alpha(c, a) { c = _hex(c); return Qt.rgba(c.r, c.g, c.b, a) }
    // Move lightness away from the background until the ratio is met (as Fedora Glass does).
    function ensure(c, bg, ratio) {
        c = _hex(c); bg = over(bg, dark ? "#000000" : "#ffffff")
        var flat = over(c, bg)
        if (contrast(flat, bg) >= ratio) return c
        var h = c.hslHue, s = c.hslSaturation, l = c.hslLightness
        var step = contrast("#ffffff", bg) > contrast("#000000", bg) ? 0.01 : -0.01
        var out = c
        for (var i = 0; i < 100; i++) {
            l = Math.max(0, Math.min(1, l + step))
            out = Qt.hsla(h < 0 ? 0 : h, s, l, 1)
            if (contrast(over(alpha(out, c.a), bg), bg) >= ratio || l <= 0 || l >= 1) break
        }
        return alpha(out, c.a)
    }

    // ---- surfaces -------------------------------------------------------------------------
    // Token colours are CSS "#RRGGBBAA"; Qt reads 8-digit hex as "#AARRGGBB", so reorder them.
    // (Fallbacks below are written the Qt way.)
    function _tok(name, fallback) {
        if (!tokens || tokens[name] === undefined) return fallback
        var v = tokens[name]
        if (typeof v === "string" && v.length === 9 && v.charAt(0) === "#")
            return "#" + v.substring(7, 9) + v.substring(1, 7)
        return v
    }
    // Content is solid: the reading surface. Cards sit on it.
    readonly property color canvas: alpha(_tok("view", dark ? "#17181c" : "#f6f7fb"), 1)
    readonly property color card: dark ? over(_tok("card", "#12ffffff"), canvas) : "#ffffff"
    readonly property color cardHover: over(hover, card)
    // The functional layer: the sidebar. See-through only when something blurs the desktop
    // behind the window, and never so thin that text loses 4.5:1 over a white or black wallpaper.
    readonly property real chromeFloor: highContrast ? 1 : 0.84
    readonly property bool translucent: glass && !reduceTransparency && !highContrast
    readonly property color chromeTint: alpha(_tok("window_chrome", dark ? "#1e2025" : "#f3f5f9"), 1)
    readonly property color chrome: translucent
        ? alpha(chromeTint, Math.max(_hex(_tok("window_chrome", "#00000000")).a, chromeFloor))
        : (dark ? "#202227" : "#ebedf2")
    // The chrome as it ends up on screen, at its worst, for contrast checks.
    readonly property color chromeWorst: translucent
        ? over(chrome, dark ? "#ffffff" : "#000000") : chrome
    readonly property color floating: alpha(_tok("floating", dark ? "#1e2025" : "#f3f5f9"), 1)
    readonly property color scrim: dark ? "#8c000000" : "#33000000"

    // Lines and light
    readonly property color edge: highContrast ? (dark ? "#99ffffff" : "#99000000")
                                               : (dark ? "#17ffffff" : "#1a000000")
    // The edge of a text field, a stepper or a drop-down: what shows where to type or pick, so it
    // keeps 3:1 against the surfaces it sits on (WCAG 1.4.11).
    readonly property color controlEdge: highContrast ? edge : ensure(ensure(dark ? "#5c5f68" : "#8d9099", card, uiRatio), floating, uiRatio)
    readonly property color controlEdgeOnChrome: highContrast ? edge : ensure(dark ? "#5c5f68" : "#8d9099", chromeWorst, uiRatio)
    readonly property color glassEdge: _tok("edge", dark ? "#2bffffff" : "#1a000000")
    readonly property color divider: highContrast ? edge : _tok("divider", dark ? "#17ffffff" : "#14000000")
    readonly property color rim: _tok("highlight", dark ? "#60ffffff" : "#daffffff")
    readonly property color shadow: _tok("shadow", dark ? "#5c000000" : "#29000000")
    readonly property color hover: _tok("hover", dark ? "#14ffffff" : "#0d000000")
    readonly property color pressed: _tok("active", dark ? "#24ffffff" : "#1a000000")

    // Text. fgDim is checked against the dimmest place it can land.
    readonly property color fg: alpha(_tok("fg", dark ? "#f4f5f9" : "#1a1b20"), 1)
    readonly property color fgDim: highContrast ? fg : ensure(alpha(fg, 0.70), _dimmestSurface(), textRatio)
    readonly property color fgDisabled: alpha(fg, 0.40)
    // Dim text on the sidebar: checked where it can land there at worst, which is on the search
    // field or a hovered or selected row, over glass with a white (dark look) or black (light look)
    // wallpaper behind it.
    readonly property color fgDimOnChrome: {
        if (highContrast) return fg
        var cands = [chromeWorst, over(fieldOnChrome, chromeWorst), over(hover, chromeWorst), over(selectedRow, chromeWorst)]
        // The least ink that passes everywhere: 70 % of the text colour, more only where needed.
        for (var a = 0.70; a < 1.0; a += 0.01) {
            var c = alpha(fg, a), ok = true
            for (var i = 0; i < cands.length && ok; i++) if (contrast(over(c, cands[i]), cands[i]) < textRatio) ok = false
            if (ok) return c
        }
        return fg
    }
    function _dimmestSurface() {
        // The surfaces dim text sits on: canvas, card, chrome (worst case), floating.
        var cands = [canvas, card, chromeWorst, floating], worst = cands[0], w = 99
        for (var i = 0; i < cands.length; i++) {
            var r = contrast(over(alpha(fg, 0.70), cands[i]), cands[i])
            if (r < w) { w = r; worst = cands[i] }
        }
        return worst
    }

    // Contrast targets, with margin above WCAG's 4.5:1 and 3:1, so a rounding step, a wallpaper or
    // a token change never lands a pair on the line.
    readonly property real textRatio: 4.8
    readonly property real uiRatio: 3.2
    // Accent: the GNOME accent, with shades derived so every use passes.
    readonly property color accentBase: gnomeAccents[accentName] || _tok("accent", gnomeAccents.blue)
    readonly property bool _yellowish: {
        var c = _hex(accentBase)
        return c.hslHue >= 0.09 && c.hslHue <= 0.19 && c.hslLightness > 0.3
    }
    // A filled control (primary button, switch track, selected segment) and the text on it.
    readonly property color accentFill: _yellowish ? _lightenFor(accentBase, "#1a1b20", textRatio) : _darkenFor(accentBase, "#ffffff", textRatio)
    readonly property color onAccent: _yellowish ? "#1a1b20" : "#ffffff"
    // The accent as text or an icon on the content, and as a control edge (3:1).
    readonly property color accentText: ensure(accentBase, _accentTextSurface(), textRatio)
    readonly property color accentTextOnCanvas: ensure(accentText, canvas, textRatio)
    readonly property color accentControl: ensure(accentFill, card, uiRatio)
    // A switch's "on" track, a slider's filled part, a progress bar: 3.2:1 against the card and the
    // sheet, and the white knob 3.2:1 against it, in every accent and scheme (the fill alone is tuned
    // for text on it, which leaves dark cards near 3:1).
    readonly property color accentTrack: _track(accentFill)
    function _track(fill) {
        return ensure(ensure(ensure(fill, card, uiRatio), floating, uiRatio), knob, uiRatio)
    }
    readonly property color focusRing: ensure(ensure(ensure(accentBase, canvas, uiRatio), floating, uiRatio), card, uiRatio)
    readonly property color selectionWash: alpha(accentBase, dark ? 0.26 : 0.14)
    // Every shade derived from one GNOME accent, as the properties above derive them, with the
    // contrast each one reaches. The components sheet shows all nine; the spec tabulates them.
    function accentPack(name) {
        var base = gnomeAccents[name] || gnomeAccents.blue, c = _hex(base)
        var yellow = c.hslHue >= 0.09 && c.hslHue <= 0.19 && c.hslLightness > 0.3
        var fill = yellow ? _lightenFor(base, "#1a1b20", textRatio) : _darkenFor(base, "#ffffff", textRatio)
        var on = yellow ? "#1a1b20" : "#ffffff"
        var text = ensure(base, _accentTextSurface(), textRatio), control = ensure(fill, card, uiRatio), ring = ensure(ensure(ensure(base, canvas, uiRatio), floating, uiRatio), card, uiRatio)
        var track = _track(fill)
        return { name: name, base: base, fill: fill, on: on, text: text, control: control, ring: ring, track: track,
                 rOn: contrast(on, fill), rText: contrast(over(text, card), card),
                 rControl: contrast(over(control, card), card), rRing: contrast(over(ring, canvas), canvas),
                 rTrack: Math.min(contrast(track, card), contrast(track, floating)), rKnob: contrast(knob, track) }
    }
    // Coloured text and status colours sit on cards, the canvas and sheets: checked against the one
    // of those that is closest to them in lightness.
    function _accentTextSurface() {
        var cands = [card, canvas, floating], worst = cands[0], w = 99
        for (var i = 0; i < cands.length; i++) {
            var r = contrast(accentBase, cands[i])
            if (r < w) { w = r; worst = cands[i] }
        }
        return worst
    }
    function _lightenFor(c, fgc, ratio) {
        c = _hex(c)
        if (contrast(c, fgc) >= ratio) return c
        var h = c.hslHue, s = c.hslSaturation, l = c.hslLightness, out = c
        for (var i = 0; i < 100 && contrast(out, fgc) < ratio; i++) {
            l += 0.005
            out = Qt.hsla(h, s, l, 1)
        }
        return out
    }
    function _darkenFor(c, fgc, ratio) {
        c = _hex(c)
        if (contrast(c, fgc) >= ratio) return c
        var h = c.hslHue, s = c.hslSaturation, l = c.hslLightness, out = c
        for (var i = 0; i < 100 && contrast(out, fgc) < ratio; i++) {
            l -= 0.005
            out = Qt.hsla(h, s, l, 1)
        }
        return out
    }

    // Status colours, only for status. Text shades derived per surface.
    readonly property color success: ensure(_tok("success", dark ? "#4ad48a" : "#1f9d55"), _accentTextSurface(), textRatio)
    readonly property color warning: ensure(_tok("warning", dark ? "#f5c04f" : "#b87a00"), _accentTextSurface(), textRatio)
    readonly property color danger: ensure(_tok("destructive", dark ? "#ff6b6b" : "#d32f3f"), _accentTextSurface(), textRatio)
    readonly property color dangerFill: _darkenFor(dark ? "#e5484d" : "#d32f3f", "#ffffff", textRatio)
    function statusWash(c) { return alpha(c, dark ? 0.16 : 0.10) }

    // ---- control materials: every wash, knob, edge and lip a control uses, named once --------
    readonly property color well: dark ? "#14ffffff" : "#0f000000"             // segmented track
    readonly property color fieldOnChrome: dark ? "#1affffff" : "#14000000"    // search field on the sidebar
    readonly property color raisedFill: dark ? "#1affffff" : "#ffffff"         // secondary buttons
    readonly property color raisedEdge: highContrast ? edge : "#24000000"      // their edge (light look, high contrast)
    readonly property color raisedLight: dark ? "#0fffffff" : "#ffffff"        // 1 px of light on a raised top edge
    readonly property color fillLight: "#26ffffff"                             // the same on a filled control
    readonly property color fillHover: "#21ffffff"                             // over a filled control: lighter
    readonly property color fillPressed: "#33000000"                           // pressed: darker
    readonly property color thumb: dark ? "#33ffffff" : "#ffffff"              // the segmented control's thumb
    // The selected segment's outline: 3:1 against the track, so the selected state doesn't rest
    // on the fill and the weight alone (WCAG 1.4.11).
    readonly property color thumbEdge: highContrast ? fg : ensure(dark ? "#6a6d76" : "#9a9da6", over(well, card), uiRatio)
    readonly property color thumbShadow: dark ? "#00000000" : "#14000000"
    readonly property color knob: "#ffffff"                                    // switch and slider knobs
    readonly property color knobDisabled: dark ? "#8a8c92" : "#d4d6db"
    readonly property color knobEdge: "#1f000000"
    readonly property color knobShadow: "#2e000000"
    readonly property color keycap: dark ? "#1fffffff" : "#ffffff"
    readonly property color keycapEdge: highContrast ? edge : (dark ? "#24ffffff" : "#26000000")
    readonly property color lip: dark ? "#40000000" : "#1f000000"              // a key cap's bottom edge
    readonly property color sunken: dark ? "#33000000" : "#0a000000"           // the command box
    readonly property color selectedRow: dark ? "#1fffffff" : "#14000000"      // the sidebar's selected row
    readonly property color softWash: dark ? "#12ffffff" : "#0a000000"         // an empty state's disc
    readonly property color dropShadow: dark ? "#59000000" : "#1a000000"       // under sheets and alerts
    readonly property color cardShadow: "#0d000000"
    readonly property color windowEdge: highContrast ? edge : (dark ? "#24ffffff" : "#1f000000")
    readonly property color shade: "#000000"                                   // dims under a sliding sidebar
    readonly property color onFill: "#ffffff"                                  // glyphs on a filled status disc
    readonly property color successFill: _darkenFor(success, "#ffffff", uiRatio)
    readonly property color warningFill: dark ? "#f5c04f" : "#f2b632"          // a "can't tell" disc: yellow
    readonly property color warningGlyph: "#2a1d00"                            // its glyph: dark, 11:1
    readonly property color mutedTileTop: dark ? "#6b6d75" : "#a6a8ae"         // a module icon when it is off
    readonly property color mutedTileBottom: dark ? "#4b4d55" : "#85878e"

    // Off switch and slider troughs: 3:1 against the card, so the control is visible without colour.
    readonly property color trough: ensure(ensure(dark ? "#6b6d75" : "#9a9ca3", card, uiRatio), floating, uiRatio)

    // Keep a paragraph's last line from being one short word: join the last two words.
    function tidy(s) {
        s = String(s || "")
        var i = s.lastIndexOf(" ")
        if (i < 0 || s.length - i > 14) return s
        return s.substring(0, i) + "\u00a0" + s.substring(i + 1)
    }

    // ---- type: one family, five sizes, three weights -------------------------------------
    // Inter's dynamic tracking, in em, by size: tighter as type grows.
    function tracking(px) { return px * (-0.0223 + 0.185 * Math.exp(-0.1745 * px)) }
    readonly property int regular: Font.Normal
    readonly property int semibold: Font.DemiBold
    readonly property int bold: Font.Bold
    readonly property real captionSize: 12 * textScale
    readonly property real bodySize: 14 * textScale
    readonly property real headlineSize: 17 * textScale
    readonly property real titleSize: 22 * textScale
    readonly property real largeSize: 28 * textScale
    function lineHeight(px) {
        return px <= 12.5 ? px * 1.333 : (px <= 15 ? px * 1.43 : (px <= 18 ? px * 1.3 : px * 1.25))
    }

    // ---- spacing, radii, sizes (4 px grid) -------------------------------------------------
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 20
    readonly property int s6: 24
    readonly property int s8: 32
    readonly property int s10: 40
    readonly property int s12: 48

    readonly property int windowRadius: _tok("window_radius", 16)
    readonly property int windowMargin: 20      // shadow margin around the card (none when maximized or tiled)
    readonly property int radiusCard: 12        // cards, grouped lists, the map, preview stages
    readonly property int radiusControl: 8      // buttons, fields, drop-downs, steppers, sidebar rows
    readonly property int radiusInner: 4        // thumbs inside a control (control - 4 px padding)
    readonly property int radiusSheet: 16       // sheets and dialogs

    readonly property int controlHeight: Math.max(32, Math.round(bodySize * 1.43) + 12)
    // Wider with larger text, so module names never cut off (304 at text size 2.0).
    readonly property int sidebarWidth: Math.round(248 + 56 * Math.max(0, Math.min(textScale, 2.0) - 1))
    readonly property int toolbarHeight: 52
    readonly property int contentMaxWidth: 880

    // ---- motion ---------------------------------------------------------------------------
    // Springs are interruptible: a new target picks up from the current position and speed.
    // Frame strips only: slows every timed animation and every spring by the same factor, so a
    // strip can sample real motion at even steps. Springs keep their shape (stiffness / k^2,
    // damping / k). Always 1 in the product.
    property real motionScale: 1
    readonly property int fast: Math.round((reduceMotion ? 0 : 120) * motionScale)     // hover and press colour
    readonly property int base: Math.round((reduceMotion ? 120 : 200) * motionScale)   // state changes, cross-fades
    readonly property int slow: Math.round((reduceMotion ? 150 : 320) * motionScale)   // page changes, sheets
    readonly property real springStiffness: 4.2 / (motionScale * motionScale)
    readonly property real springDamping: 0.32 / motionScale
}
