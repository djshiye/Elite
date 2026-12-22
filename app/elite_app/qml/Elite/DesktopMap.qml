import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import QtQuick.Window
import "glyphs.js" as Glyphs

// The Overview's map: this desktop in miniature, in the screen's own shape. A small map draws the
// panel, its icons, the window and the menus larger than true scale (detail, at most 2x), so its
// parts read at 1x: a 48 px panel on a 1920 px screen would otherwise be a 12 px strip with 6 px
// icons. A map large enough is at true scale. Everything in it comes from the settings that shape
// the desktop: the wallpaper GNOME shows (read only, never copied), Dash to
// Panel's panel where it really is and as thick as it really is, Fedora Glass's frost, tint and
// corners on the panel, menus and windows, and which panel icons are on. Labels name each part
// by what it does. The sidebar is the legend: pointing at a module there lights its part here,
// and pointing here lights the module there. For the keyboard and screen readers the map is one
// stop: the arrow keys move between its parts, which are named buttons, and Enter opens one.
FocusScope {
    id: map
    property string hoverModule: ""
    property bool legendOnLeft: true                 // the sidebar is the legend (else the list below)
    // ---- what the map reads, all read only -----------------------------------------------------
    property url wallpaper: ""                       // picture-uri or picture-uri-dark: the bridge passes file:// jpg or png only
    property string pictureOptions: "zoom"           // org.gnome.desktop.background picture-options
    property color primaryColor: "#023c88"           // ... primary-color, secondary-color, color-shading-type
    property color secondaryColor: "#5789ca"
    property string shadingType: "solid"
    property size screenSize: Qt.size(1920, 1080)    // the monitor the window is on, in logical px
    property string buttonLayout: "appmenu:close"    // org.gnome.desktop.wm.preferences button-layout
    signal hovered(string id)
    signal activated(string id)

    readonly property int rev: Store.revision
    // The scene is the screen made smaller by detail, so the panel and the window's parts (which keep
    // their real sizes) take more of it; the screen's shape stays the same.
    readonly property real detail: Math.max(1, Math.min(2, 0.5 * Math.max(640, screenSize.width) / Math.max(1, width)))
    readonly property real sw: Math.max(640, screenSize.width) / detail
    readonly property real sh: Math.max(400, screenSize.height) / detail
    readonly property real k: width / sw                                 // map px per scene px (0.5 or more)
    readonly property real pictureH: Math.round(width * sh / sw)
    // At large text sizes the bar takes more lines, so nothing in it is cut off: the name, its state
    // and "Click to open" on the first, what the part does below it; the hint wraps. Its height is
    // fixed for a text size, so pointing at parts never moves the page.
    readonly property bool barTwoLines: Theme.textScale > 1.2
    FontMetrics { id: barLine; font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize }
    readonly property real barH: barTwoLines ? Math.ceil(2 * Theme.s3 + 3 * barLine.height + 2)
                                             : Math.round(Theme.controlHeight + 12)
    implicitHeight: pictureH + barH
    activeFocusOnTab: true
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Map of your desktop")
    Accessible.description: qsTr("The arrow keys move between its parts. Enter opens one.")

    // ---- state ---------------------------------------------------------------------------------
    function mstate(id) { rev; return Store.status(id).state }
    function isOn(id) { var s = mstate(id); return s !== "off" && s !== "not-installed" }
    function problem(id) { var s = mstate(id); return (s === "error" || s === "outdated" || s === "needs-relogin") ? s : "" }
    function val(id, key) { rev; return Store.value(id, key) }
    function num(v, d) { var n = Number(v); return (v === null || v === undefined || v === "" || isNaN(n)) ? d : n }
    function lerp(a, b, t) { return a + (b - a) * t }
    // Dash to Panel keeps some settings per monitor: a plain value, or a JSON map of monitor to value.
    function first(v) {
        if (typeof v === "string" && v.length && v.charAt(0) === "{") {
            try { var o = JSON.parse(v); for (var a in o) return o[a] } catch (e) { return undefined }
        }
        if (v !== null && typeof v === "object") { for (var b in v) return v[b] }
        return v
    }
    // A CSS colour as Spawn stores it: rgb(), rgba() or #hex.
    function css(s, fallback) {
        var m = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/.exec(String(s || ""))
        if (m) return Qt.rgba(m[1] / 255, m[2] / 255, m[3] / 255, m[4] === undefined ? 1 : Number(m[4]))
        return /^#[0-9a-f]{3,8}$/i.test(String(s || "")) ? Qt.color(s) : fallback
    }

    // Fedora Glass, as fedoraglass.palette computes it.
    readonly property bool fgOn: isOn("fedora-glass")
    readonly property real frost: Math.max(0, Math.min(1, num(val("fedora-glass", "frost"), 0)))
    readonly property bool fgReduce: fgOn && val("fedora-glass", "reduce_transparency") === true
    readonly property bool glassPanel: fgOn && val("fedora-glass", "glass_panel") === true
    readonly property bool glassMenus: fgOn && val("fedora-glass", "glass_menus") === true
    readonly property bool glassWindows: fgOn && val("fedora-glass", "blur_app_windows") === true && !fgReduce
    readonly property real frostBlur: fgReduce ? 0 : Math.round(lerp(4, 48, frost * frost))      // frost_blur()
    readonly property real fgRadius: num(val("fedora-glass", "radius"), 15)
    readonly property real rim: num(val("fedora-glass", "highlight"), 0.9)
    readonly property bool lightShell: fgOn && String(val("fedora-glass", "scheme")) === "light"
    readonly property real winRadius: fgOn ? fgRadius : 12
    readonly property var appSurf: { rev; return surfaces(Theme.dark) }     // app windows follow the colour scheme
    readonly property var shellSurf: { rev; return surfaces(!lightShell) }  // the Shell is dark unless Fedora Glass says light
    function surfaces(dark) {
        if (!fgOn)   // GNOME's own look
            return dark ? { chrome: "#2e2e32", window: "#222226", popover: "#36363a", edge: "#24ffffff", fg: "#ffffff" }
                        : { chrome: "#ffffff", window: "#fafafb", popover: "#ffffff", edge: "#1f000000", fg: "#1a1b20" }
        var f = frost, tint = val("fedora-glass", "tint") || "#8fa8c8", s = num(val("fedora-glass", "tint_strength"), 0.04)
        var base, a
        if (dark) {
            base = Theme.mix(Theme.mix("#17181d", tint, s * 0.55), "#ffffff", lerp(0.02, 0.11, f))
            a = [lerp(0.24, 0.66, f), lerp(0.50, 0.78, f), lerp(0.78, 0.90, f)]
        } else {
            base = Theme.mix(Theme.mix("#f5f6fa", tint, s * 0.45), "#ffffff", lerp(0, 0.25, f))
            a = [lerp(0.40, 0.76, f), lerp(0.52, 0.82, f), lerp(0.80, 0.93, f)]
        }
        if (fgReduce) a = [0.97, 0.97, 0.97]
        return { chrome: Theme.alpha(base, a[0]), window: Theme.alpha(base, a[1]), popover: Theme.alpha(base, a[2]),
                 edge: dark ? "#2bffffff" : "#1a000000", fg: dark ? "#f4f5f9" : "#1a1b20" }
    }

    // Dash to Panel's own colours (Fedora Glass writes them when it is on), or GNOME's top bar.
    readonly property color panelFill: {
        rev
        if (!geo.dtp) return glassPanel ? shellSurf.chrome : "#000000"
        var bg = val("dash-to-panel", "trans-use-custom-bg") === false ? "#000000" : (val("dash-to-panel", "trans-bg-color") || "#000000")
        var o = val("dash-to-panel", "trans-use-custom-opacity") === false ? 1 : num(val("dash-to-panel", "trans-panel-opacity"), 1)
        return Theme.alpha(bg, o)
    }
    readonly property color panelInk: lightShell ? "#1a1b20" : "#f4f5f9"

    readonly property var roles: ({
        "dash-to-panel": qsTr("Taskbar"), "spawn": qsTr("App menu"), "trayicons": qsTr("Tray"),
        "wheelguard": qsTr("Scroll guard"), "clipperino": qsTr("Clipboard"), "extension-list": qsTr("Extensions"),
        "soundmix": qsTr("Volume"),
        "fedora-glass": qsTr("Glass"), "just-perfection": qsTr("Shell tweaks"), "deja-window": qsTr("Window memory")
    })
    readonly property var labels: ({
        "fedora-glass": qsTr("Glass on the panel, menus and windows."),
        "dash-to-panel": qsTr("The panel with your apps."),
        "spawn": qsTr("The app menu, at the start of the panel."),
        "trayicons": qsTr("Icons of apps running in the background."),
        "wheelguard": qsTr("Stops stray scroll-wheel jumps. Icon in the panel."),
        "clipperino": qsTr("Clipboard history. Icon in the panel."),
        "soundmix": qsTr("A volume slider for every app. Icon in the panel."),
        "extension-list": qsTr("Turns extensions on and off. Icon in the panel."),
        "just-perfection": qsTr("Fine-tunes the clock, menus and the rest of GNOME."),
        "deja-window": qsTr("Opens windows where you left them.")
    })
    function describe(id) {
        if (id !== "dash-to-panel") return labels[id] || ""
        var e = geo.edge
        return e === "TOP" ? qsTr("The panel with your apps, along the top.")
             : e === "LEFT" ? qsTr("The panel with your apps, down the left side.")
             : e === "RIGHT" ? qsTr("The panel with your apps, down the right side.")
             : qsTr("The panel with your apps, along the bottom.")
    }
    readonly property var stateWords: ({ "off": qsTr("off"), "error": qsTr("needs attention"), "outdated": qsTr("needs an update"),
                                         "needs-relogin": qsTr("log out to finish"), "not-installed": qsTr("not installed") })

    // ---- the desktop, in screen px ----------------------------------------------------------------
    readonly property var geo: { rev; return layout() }
    function layout() {
        var W = sw, H = sh
        var inst = function(id) { return mstate(id) !== "not-installed" }
        var dtp = isOn("dash-to-panel")
        // Dash to Panel's panel, from its settings (also when it is off: then it is drawn as a
        // dashed outline where it would be, and GNOME's own top bar holds the rest).
        var dEdge = String(first(val("dash-to-panel", "panel-positions")) || "BOTTOM").toUpperCase()
        if (["TOP", "BOTTOM", "LEFT", "RIGHT"].indexOf(dEdge) < 0) dEdge = "BOTTOM"
        var dSize = Math.max(16, num(first(val("dash-to-panel", "panel-sizes")), 48))
        var tb = num(val("dash-to-panel", "panel-top-bottom-margins"), 0), sd = num(val("dash-to-panel", "panel-side-margins"), 0)
        function panelRect(edge, ps, gE, gL) {
            return edge === "BOTTOM" ? { x: gL, y: H - gE - ps, w: W - 2 * gL, h: ps }
                 : edge === "TOP" ? { x: gL, y: gE, w: W - 2 * gL, h: ps }
                 : edge === "LEFT" ? { x: gE, y: gL, w: ps, h: H - 2 * gL }
                 : { x: W - gE - ps, y: gL, w: ps, h: H - 2 * gL }
        }
        var dVert = dEdge === "LEFT" || dEdge === "RIGHT"
        var dRect = panelRect(dEdge, dSize, dVert ? sd : tb, dVert ? tb : sd)
        dRect.rad = 4 * num(val("dash-to-panel", "global-border-radius"), 0)
        var edge = dtp ? dEdge : "TOP"
        var vertical = edge === "LEFT" || edge === "RIGHT"
        var P = dtp ? dRect : panelRect("TOP", 32, 0, 0)       // GNOME's top bar: 32 px
        if (!dtp) P.rad = 0
        var L = vertical ? P.h : P.w, T = vertical ? P.w : P.h
        function slot(u, len, th) {
            th = th === undefined ? T : th
            return vertical ? { x: P.x + (T - th) / 2, y: P.y + u, w: th, h: len }
                            : { x: P.x + u, y: P.y + (T - th) / 2, w: len, h: th }
        }
        function inner(r) {   // where a label's line meets a part: on the panel edge that faces the desktop
            var cx = r.x + r.w / 2, cy = r.y + r.h / 2
            return edge === "BOTTOM" ? { x: cx, y: P.y, lane: "panel" } : edge === "TOP" ? { x: cx, y: P.y + P.h, lane: "panel" }
                 : edge === "LEFT" ? { x: P.x + P.w, y: cy, lane: "panel" } : { x: P.x, y: cy, lane: "panel" }
        }
        // A module that is off keeps its place, drawn as a dashed outline: the map shows what is
        // off, not only what is on.
        var items = [], spots = {}, anchors = {}, u = 0

        // The start of the panel: Spawn's button, then the apps (Dash to Panel only).
        if (inst("spawn")) {
            var sb = slot(u, T)
            items.push({ kind: isOn("spawn") ? "spawn" : "slot", r: sb, size: Math.min(num(val("spawn", "menu-button-icon-size"), 24), T - 8) })
            spots["spawn"] = [sb]; anchors["spawn"] = inner(sb)
            u += T
        }
        var appsTo = u
        if (dtp) {
            var pad = num(val("dash-to-panel", "appicon-padding"), 4), mar = num(val("dash-to-panel", "appicon-margin"), 8)
            var dotPos = String(val("dash-to-panel", "dot-position") || "BOTTOM").toUpperCase()
            var dot = Math.max(num(val("dash-to-panel", "dot-size"), 3), 1.4 / Math.max(k, 0.01))
            var dotOn = val("dash-to-panel", "dot-color-1") || "#ffffff"
            var dotOff = val("dash-to-panel", "dot-color-unfocused-1") || dotOn
            var tiles = [["#5b8def", 2], ["#e8a33d", 1], ["#46a37a", 0], ["#9a6fdc", 1], ["#d8575b", 0], ["#2fa3b8", 1], ["#7d8796", 1]]
            u += mar
            var appsFrom = u
            for (var i = 0; i < tiles.length; i++) {
                items.push({ kind: "app", r: slot(u, T), size: Math.max(8, T - 2 * pad), color: tiles[i][0], dots: tiles[i][1],
                             focused: i === 0, dotPos: dotPos, dot: dot, dotOn: dotOn, dotOff: dotOff })
                u += T + mar
            }
            appsTo = u - mar
            spots["dash-to-panel"] = [P]
            anchors["dash-to-panel"] = inner(slot((appsFrom + appsTo) / 2 - 1, 2))
        } else if (inst("dash-to-panel")) {
            dRect.slot = true
            items.push({ kind: "slot", r: dRect, rad: dRect.rad })
            spots["dash-to-panel"] = [dRect]
            anchors["dash-to-panel"] = dEdge === "TOP" ? { x0: dRect.x, x1: dRect.x + dRect.w, y: dRect.y + dRect.h, lane: "flag", dir: 1 }
                                     : dEdge === "BOTTOM" ? { x0: dRect.x, x1: dRect.x + dRect.w, y: dRect.y, lane: "flag", dir: -1 }
                                     : { x0: dRect.x, x1: dRect.x + dRect.w, y: dRect.y + dRect.h * 0.5, lane: "flag", dir: -1 }
        }

        // The end of the panel, laid out backwards: show desktop, system menu, clock, then the
        // icons of SoundMix, Extension List, Clipperino and Wheelguard, then Tray Icons' app icons.
        var e = L
        if (dtp) e -= num(val("dash-to-panel", "showdesktop-button-width"), 8)
        var sysLen = 3 * 22 + 16
        items.push({ kind: "system", r: slot(e - sysLen, sysLen) })
        e -= sysLen
        var clockLen = vertical ? Math.round(T * 0.92) : 62
        var clock = dtp ? slot(e - clockLen, clockLen) : slot((L - clockLen) / 2, clockLen)
        items.push({ kind: "clock", r: clock })
        if (dtp) e -= clockLen
        if (inst("just-perfection")) { spots["just-perfection"] = [clock]; anchors["just-perfection"] = inner(clock) }
        var ind = ["soundmix", "extension-list", "clipperino", "wheelguard"]
        for (var j = 0; j < ind.length; j++) {
            if (!inst(ind[j])) continue
            var ir = slot(e - 30, 30)
            items.push({ kind: isOn(ind[j]) ? "indicator" : "slot", id: ind[j], r: isOn(ind[j]) ? ir : slot(e - 26, 22, 22) })
            spots[ind[j]] = [ir]; anchors[ind[j]] = inner(ir)
            e -= 30
        }
        if (inst("trayicons")) {
            var tsz = num(val("trayicons", "icon-size"), 18), tsp = num(val("trayicons", "icon-spacing"), 6)
            var glyphs = ["message-circle", "cloud", "gamepad-2", "music"]
            var tlen = glyphs.length * tsz + (glyphs.length - 1) * tsp + 16
            var tr = slot(e - tlen, tlen)
            items.push({ kind: isOn("trayicons") ? "tray" : "slot", r: isOn("trayicons") ? tr : slot(e - tlen + 4, tlen - 8, tsz + 6),
                         size: tsz, spacing: tsp, glyphs: glyphs })
            spots["trayicons"] = [tr]; anchors["trayicons"] = inner(tr)
            e -= tlen
        }

        // The desktop's free area, one window on it, and where Deja Window will open it next.
        var area = { x: 0, y: 0, w: W, h: H }
        if (edge === "BOTTOM") area.h = P.y
        else if (edge === "TOP") { area.y = P.y + P.h; area.h = H - area.y }
        else if (edge === "LEFT") { area.x = P.x + P.w; area.w = W - area.x }
        else area.w = P.x
        if (!dtp && dEdge === "BOTTOM") area.h -= dRect.h
        var win = { x: Math.round(area.x + area.w * 0.2), y: Math.round(area.y + area.h * 0.15),
                    w: Math.round(area.w * 0.42), h: Math.round(area.h * 0.5) }
        var ghost = { x: win.x + Math.round(area.w * 0.12), y: win.y + Math.round(area.h * 0.11), w: win.w, h: win.h, ghost: true }

        // Fedora Glass: the panel's open middle, and the window.
        var freeFrom = dtp ? appsTo : u, freeTo = dtp ? e : (L - clockLen) / 2
        var mid = slot(freeFrom + 8, Math.max(8, freeTo - freeFrom - 16))
        if (inst("fedora-glass")) {
            if (!fgOn || glassPanel) { spots["fedora-glass"] = glassPanel ? [P, win] : [mid, win]; anchors["fedora-glass"] = inner(slot((freeFrom + freeTo) / 2 - 1, 2)) }
            else { spots["fedora-glass"] = [win]; anchors["fedora-glass"] = { x0: win.x, x1: win.x + win.w, y: win.y, lane: "flag", dir: -1, prefer: 0.86 } }
        }
        if (inst("deja-window")) {
            spots["deja-window"] = isOn("deja-window") ? [win, ghost] : [win]
            anchors["deja-window"] = { x0: win.x, x1: win.x + win.w, y: win.y, lane: "flag", dir: -1, prefer: 0.14 }
        }

        // Spawn's menu and Clipperino's history, shown while they are pointed at (when on).
        var menu = null, clip = null
        if (spots["spawn"] && isOn("spawn")) {
            var sp = spots["spawn"][0]
            var mw = num(val("spawn", "left-panel-width"), 290) + num(val("spawn", "right-panel-width"), 205) + 24
            var mh = Math.min(num(val("spawn", "menu-height"), 550), area.h - 16)
            menu = edge === "BOTTOM" ? { x: Math.max(6, sp.x + 4), y: P.y - 8 - mh, w: mw, h: mh }
                 : edge === "TOP" ? { x: Math.max(6, sp.x + 4), y: P.y + P.h + 8, w: mw, h: mh }
                 : edge === "LEFT" ? { x: P.x + P.w + 8, y: Math.max(6, sp.y + 4), w: mw, h: mh }
                 : { x: P.x - 8 - mw, y: Math.max(6, sp.y + 4), w: mw, h: mh }
        }
        if (spots["clipperino"] && isOn("clipperino")) {
            var cr = spots["clipperino"][0], cw = 420, ch = 480
            var cx = Math.max(area.x + 8, Math.min(area.x + area.w - cw - 8, cr.x + cr.w / 2 - cw / 2))
            var cy = Math.max(area.y + 8, Math.min(area.y + area.h - ch - 8, cr.y + cr.h / 2 - ch / 2))
            clip = edge === "BOTTOM" ? { x: cx, y: P.y - 8 - ch, w: cw, h: ch }
                 : edge === "TOP" ? { x: cx, y: P.y + P.h + 8, w: cw, h: ch }
                 : edge === "LEFT" ? { x: P.x + P.w + 8, y: cy, w: cw, h: ch }
                 : { x: P.x - 8 - cw, y: cy, w: cw, h: ch }
        }
        return { dtp: dtp, edge: edge, vertical: vertical, P: P, T: T, items: items, spots: spots, anchors: anchors,
                 win: win, ghost: ghost, mid: mid, menu: menu, clip: clip }
    }

    readonly property var trayGroup: ["trayicons", "wheelguard", "clipperino", "extension-list", "soundmix", "just-perfection"]
    // The parts, in the order the arrow keys visit them.
    readonly property var order: ["spawn", "dash-to-panel", "fedora-glass", "trayicons", "wheelguard", "clipperino",
                                  "extension-list", "soundmix", "just-perfection", "deja-window"]
    readonly property var regions: {
        var out = []
        for (var i = 0; i < order.length; i++) {
            var s = geo.spots[order[i]]
            // A part of the picture is a button only for a module Elite has (a broken install may lack some).
            if (s && s.length && Store.module(order[i]))
                out.push({ id: order[i], r: order[i] === "fedora-glass" && glassPanel ? geo.mid : s[0] })
        }
        return out
    }
    // What the pointer is over: a label first, then the smallest part.
    function hit(px, py) {
        var list = chips.ok ? chips.list : []
        for (var c = 0; c < list.length; c++) {
            var q = list[c]
            var on = q.group ? q.group.indexOf(hoverModule) >= 0 : q.id === hoverModule
            if ((chipsRest || on) && px >= q.x && px <= q.x + q.w && py >= q.y && py <= q.y + q.h) return q.id
        }
        var x = px / k, y = py / k
        var tests = ["wheelguard", "clipperino", "extension-list", "soundmix", "spawn", "just-perfection", "trayicons"]
        for (var i = 0; i < tests.length; i++) {
            var s = geo.spots[tests[i]]
            if (s && inRect(x, y, s[0])) return tests[i]
        }
        var fg = geo.spots["fedora-glass"]
        if (fg && fg[0] !== geo.win && inRect(x, y, geo.mid)) return "fedora-glass"
        var dp = geo.spots["dash-to-panel"]
        if (dp && inRect(x, y, dp[0])) return "dash-to-panel"
        if (geo.spots["deja-window"] && inRect(x, y, geo.win)) return "deja-window"
        if (geo.spots["fedora-glass"] && inRect(x, y, geo.win)) return "fedora-glass"
        return ""
    }
    function inRect(x, y, r) { return r && x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h }

    // ---- the labels: role words with leader lines to their parts --------------------------------
    // Side by side where there is room; where parts sit close together the labels step away from
    // the panel, so no label covers another or another's line. All or none: if they can't fit
    // (a narrow window, large text), the map shows a part's name only when it is pointed at.
    FontMetrics { id: fm; font.family: Theme.fontFamily; font.pixelSize: Theme.captionSize; font.weight: Theme.semibold }
    readonly property real chipH: Math.round(Theme.captionSize * 1.5 + 5)
    readonly property var chips: { rev; width; hoverModule; Theme.captionSize; var a = layoutChips(true); return a.ok ? a : layoutChips(false) }
    function layoutChips(withIcons) {
        var G = geo, pw = width, ph = pictureH, items = []
        if (pw < 100) return { ok: false, list: [] }
        for (var i = 0; i < order.length; i++) {
            var id = order[i], a = G.anchors[id]
            if (!a || !Store.module(id)) continue
            var st = mstate(id), text = chipText(id)
            var w = Math.ceil(fm.advanceWidth(text)) + (withIcons ? chipH - 6 + 12 : 18) + (problem(id) ? Theme.captionSize + 6 : 0)
            items.push({ id: id, ax: a.x !== undefined ? Math.round(a.x * k) + 0.5 : 0, ay: Math.round(a.y * k), lane: a.lane,
                         dir: a.dir || -1, x0: a.x0, x1: a.x1, prefer: a.prefer, w: w, h: chipH, icon: withIcons, text: text, st: st })
        }
        // The tray modules share one label, so the panel's right end isn't a ladder of lines:
        // their icons, "In the tray", and a bracket over the part of the panel they live in. Pointed
        // at or focused, one of them, the label says which.
        var members = items.filter(function(c) { return c.lane === "panel" && trayGroup.indexOf(c.id) >= 0 })
        if (members.length >= 2) {
            items = items.filter(function(c) { return members.indexOf(c) < 0 })
            var litId = trayGroup.indexOf(hoverModule) >= 0 && members.some(function(c) { return c.id === hoverModule }) ? hoverModule : ""
            var gtext = litId ? chipText(litId) : qsTr("In the tray")
            var iconW = withIcons ? (chipH - 6) + (members.length - 1) * (chipH - 6 - 4) : 0
            var bad = members.some(function(c) { return problem(c.id) !== "" })
            var gw = Math.ceil(fm.advanceWidth(gtext)) + (withIcons ? iconW + 15 : 18) + (bad ? Theme.captionSize + 6 : 0)
            var axs = members.map(function(c) { return c.ax }), ays = members.map(function(c) { return c.ay })
            var g = { id: litId || members[0].id, group: members.map(function(c) { return c.id }), lane: "panel", dir: -1,
                      w: gw, h: chipH, icon: withIcons, text: gtext, st: litId ? mstate(litId) : "on", iconW: iconW,
                      span: G.vertical ? [Math.min.apply(null, ays), Math.max.apply(null, ays)] : [Math.min.apply(null, axs), Math.max.apply(null, axs)] }
            g.ax = G.vertical ? members[0].ax : Math.round((g.span[0] + g.span[1]) / 2) + 0.5
            g.ay = G.vertical ? Math.round((g.span[0] + g.span[1]) / 2) : members[0].ay
            items.push(g)
        }
        var gap = 6, rowGap = 5, lift = 10
        var lane = items.filter(function(c) { return c.lane === "panel" })
        if (!G.vertical) {
            var down = G.edge === "TOP"
            var left = lane.filter(function(c) { return c.ax < pw / 2 })
            var right = lane.filter(function(c) { return c.ax >= pw / 2 })
            left.sort(function(p, q) { return p.ax - q.ax })
            right.sort(function(p, q) { return p.ax - q.ax })
            for (var l = left.length - 1; l >= 0; l--) {        // left half: labels run right of their line
                var c = left[l]; c.x = Math.max(6, c.ax - 8); c.row = 0
                for (var m = l + 1; m < left.length; m++) if (left[m].ax <= c.x + c.w + gap) c.row = Math.max(c.row, left[m].row + 1)
            }
            for (var r = 0; r < right.length; r++) {            // right half: labels run left of their line
                var d = right[r]; d.x = Math.min(pw - 6 - d.w, d.ax + 8 - d.w); d.row = 0
                for (var n = 0; n < r; n++) if (right[n].x + right[n].w + gap > d.x) d.row = Math.max(d.row, right[n].row + 1)
            }
            lane.forEach(function(c) {
                if (down) { c.y = c.ay + lift + c.row * (c.h + rowGap); c.pts = [Qt.point(c.ax, c.ay + 1), Qt.point(c.ax, c.y)] }
                else { c.y = c.ay - lift - c.h - c.row * (c.h + rowGap); c.pts = [Qt.point(c.ax, c.ay - 1), Qt.point(c.ax, c.y + c.h)] }
            })
        } else {                                                   // a side panel: one column beside it, spread out
            var toRight = G.edge === "LEFT"
            lane.sort(function(p, q) { return p.ay - q.ay })
            var prev = 6 - rowGap
            lane.forEach(function(c) { c.y = Math.max(c.ay - c.h / 2, prev + rowGap); prev = c.y + c.h })
            var limit = ph - 6
            for (var z = lane.length - 1; z >= 0; z--) {
                if (lane[z].y + lane[z].h > limit) lane[z].y = limit - lane[z].h
                limit = lane[z].y - rowGap
            }
            lane.forEach(function(c) {
                c.x = toRight ? c.ax + 26 : c.ax - 26 - c.w
                var ex = toRight ? c.x : c.x + c.w, bend = toRight ? c.ax + 10 : c.ax - 10
                c.pts = [Qt.point(c.ax + (toRight ? 1 : -1), c.ay), Qt.point(bend, c.ay), Qt.point(ex, c.y + c.h / 2)]
            })
        }
        // The group's bracket: across the tray parts, with the stem from its middle.
        items.forEach(function(c) {
            if (!c.group) return
            var a = c.span[0], b = c.span[1]
            if (!G.vertical) {
                var up = G.edge !== "TOP", by = up ? c.ay - 5 : c.ay + 5, ey = up ? c.y + c.h : c.y
                c.pts = [Qt.point(a, c.ay + (up ? -1 : 1)), Qt.point(a, by), Qt.point(c.ax, by), Qt.point(c.ax, ey),
                         Qt.point(c.ax, by), Qt.point(b, by), Qt.point(b, c.ay + (up ? -1 : 1))]
                c.ends = [Qt.point(a, c.ay + (up ? -1 : 1)), Qt.point(b, c.ay + (up ? -1 : 1))]
            } else {
                var tr = G.edge === "LEFT", bx = tr ? c.ax + 8 : c.ax - 8, cy = c.y + c.h / 2, ex = tr ? c.x : c.x + c.w
                var my = Math.max(a, Math.min(b, cy))
                c.pts = [Qt.point(c.ax + (tr ? 1 : -1), a), Qt.point(bx, a), Qt.point(bx, my), Qt.point(ex, cy),
                         Qt.point(bx, my), Qt.point(bx, b), Qt.point(c.ax + (tr ? 1 : -1), b)]
                c.ends = [Qt.point(c.ax + (tr ? 1 : -1), a), Qt.point(c.ax + (tr ? 1 : -1), b)]
            }
        })
        // Labels for a whole edge (a window's top, an outline): placed after the panel's, sliding
        // along the edge to the first spot where they clear everything already placed.
        var placed = items.filter(function(c) { return c.lane !== "flag" })
        items.filter(function(c) { return c.lane === "flag" }).forEach(function(c) {
            // Outside the edge first, then just inside it (a window's label can sit in its header).
            var fr = [c.prefer !== undefined ? c.prefer : 0.14, 0.86, 0.5, 0.32, 0.68]
            var tries = []
            fr.forEach(function(v) { tries.push([v, c.dir]) })
            fr.forEach(function(v) { tries.push([v, -c.dir]) })
            tries.push(tries[0])
            for (var f = 0; f < tries.length; f++) {
                var dir = tries[f][1]
                c.ax = Math.round((c.x0 + (c.x1 - c.x0) * tries[f][0]) * k) + 0.5
                c.x = c.ax < pw / 2 ? Math.max(6, c.ax - 8) : Math.min(pw - 6 - c.w, c.ax + 8 - c.w)
                if (dir < 0) { c.y = c.ay - lift - c.h; c.pts = [Qt.point(c.ax, c.ay - 1), Qt.point(c.ax, c.y + c.h)] }
                else { c.y = c.ay + lift; c.pts = [Qt.point(c.ax, c.ay + 1), Qt.point(c.ax, c.y)] }
                if (!clashes(c, placed, pw, ph)) break
            }
            placed.push(c)
        })
        // Fit: inside the picture, and no label on another label or on another label's line.
        var ok = true
        for (var s = 0; s < items.length && ok; s++)
            if (clashes(items[s], items.filter(function(o) { return o !== items[s] }), pw, ph)) ok = false
        return { ok: ok, list: items }
    }
    // A label says what the part does, and its state when that is not plain "on": in words for off,
    // with a symbol for a problem (never by colour alone).
    function chipText(id) {
        var st = mstate(id)
        return st === "off" ? qsTr("%1 · Off").arg(roles[id]) : roles[id]
    }
    function clashes(A, others, pw, ph) {
        if (A.x < 4 || A.x + A.w > pw - 4 || A.y < 4 || A.y + A.h > ph - 4) return true
        for (var t = 0; t < others.length; t++) {
            var B = others[t]
            if (A.x < B.x + B.w + 3 && B.x < A.x + A.w + 3 && A.y < B.y + B.h + 3 && B.y < A.y + A.h + 3) return true
            for (var p = 0; p + 1 < B.pts.length; p++) if (crosses(B.pts[p], B.pts[p + 1], A)) return true
            for (var q = 0; q + 1 < A.pts.length; q++) if (crosses(A.pts[q], A.pts[q + 1], B)) return true
        }
        return false
    }
    function crosses(p, q, r) {
        var n = Math.ceil(Math.max(Math.abs(q.x - p.x), Math.abs(q.y - p.y)) / 2) + 1
        for (var i = 0; i <= n; i++) {
            var x = p.x + (q.x - p.x) * i / n, y = p.y + (q.y - p.y) * i / n
            if (x > r.x - 2 && x < r.x + r.w + 2 && y > r.y - 2 && y < r.y + r.h + 2) return true
        }
        return false
    }
    // The labels step aside while a part is lit, and come back a moment after.
    readonly property bool chipsRest: hoverModule === "" && !restTimer.running
    onHoverModuleChanged: if (hoverModule === "") restTimer.restart()
    Timer { id: restTimer; interval: 260 }

    // ---- glass, as Fedora Glass draws it: the wallpaper behind, blurred, then the surface ------
    component MapGlass: Item {
        id: mg
        property Item backdrop
        property real sx: 0                  // where it sits on the screen
        property real sy: 0
        property real r: 0
        property bool roundTop: true
        property bool roundBottom: true
        property real blurPx: 0
        property color fill: "transparent"
        readonly property real pad: Math.ceil(blurPx * 1.5) + 1
        readonly property real ex: Math.max(0, sx - pad)
        readonly property real ey: Math.max(0, sy - pad)
        readonly property real ew: Math.max(1, Math.min(backdrop ? backdrop.width : 0, sx + width + pad) - ex)
        readonly property real eh: Math.max(1, Math.min(backdrop ? backdrop.height : 0, sy + height + pad) - ey)
        ShaderEffectSource {
            id: grab
            sourceItem: mg.blurPx > 0 ? mg.backdrop : null
            sourceRect: Qt.rect(mg.ex, mg.ey, mg.ew, mg.eh)
            visible: false
        }
        Item {
            id: cut
            x: mg.ex - mg.sx; y: mg.ey - mg.sy
            width: mg.ew; height: mg.eh
            visible: false
            layer.enabled: mg.blurPx > 0
            Rectangle {
                x: mg.sx - mg.ex; y: mg.sy - mg.ey
                width: mg.width; height: mg.height
                topLeftRadius: mg.roundTop ? mg.r : 0; topRightRadius: mg.roundTop ? mg.r : 0
                bottomLeftRadius: mg.roundBottom ? mg.r : 0; bottomRightRadius: mg.roundBottom ? mg.r : 0
                color: "#ffffff"
            }
        }
        MultiEffect {
            visible: mg.blurPx > 0 && mg.backdrop !== null
            x: cut.x; y: cut.y; width: cut.width; height: cut.height
            source: grab
            autoPaddingEnabled: false
            blurEnabled: true
            blurMax: 64
            blur: Math.min(1, mg.blurPx / 64)
            maskEnabled: true
            maskSource: cut
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
        Rectangle {
            anchors.fill: parent
            topLeftRadius: mg.roundTop ? mg.r : 0; topRightRadius: mg.roundTop ? mg.r : 0
            bottomLeftRadius: mg.roundBottom ? mg.r : 0; bottomRightRadius: mg.roundBottom ? mg.r : 0
            color: mg.fill
        }
    }

    // ---- the card: picture on top, a caption bar under it ----------------------------------------
    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        color: Theme.card
    }
    Rectangle {
        id: pictureMask
        width: map.width; height: map.pictureH
        topLeftRadius: Theme.radiusCard; topRightRadius: Theme.radiusCard
        visible: false
        layer.enabled: true
    }
    Item {
        id: picture
        width: map.width
        height: map.pictureH
        layer.enabled: true
        layer.textureSize: Qt.size(width * Theme.dpr, height * Theme.dpr)
        layer.effect: MultiEffect {
            maskEnabled: true
            maskSource: pictureMask
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }

        Item {
            id: scene
            width: map.sw
            height: map.sh
            scale: map.k
            transformOrigin: Item.TopLeft
            readonly property real px: 1 / Math.max(map.k, 0.01)        // one map pixel, in screen px

            // The wallpaper as GNOME draws it: its colours (primary-color, then secondary-color when
            // shaded) under the picture, which shows once loaded. Where the picture can't be read here
            // (GNOME's default is a JXL), or while it loads, the colours show alone, as GNOME shows them
            // when it can't load one. Loaded off the main thread, at most 2048 px, never cached.
            Item {
                id: backdrop
                anchors.fill: parent
                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        orientation: map.shadingType === "horizontal" ? Gradient.Horizontal : Gradient.Vertical
                        GradientStop { position: 0; color: map.primaryColor }
                        GradientStop { position: 1; color: map.shadingType === "solid" ? map.primaryColor : map.secondaryColor }
                    }
                }
                Image {
                    id: wall
                    anchors.fill: parent
                    readonly property bool allowed: map.pictureOptions !== "none"
                                                    && /^file:\/\/\/[^?#]+\.(jpe?g|png)$/i.test(String(map.wallpaper))
                    source: allowed ? map.wallpaper : ""
                    asynchronous: true
                    cache: false
                    sourceSize: Qt.size(2048, 2048)
                    fillMode: map.pictureOptions === "scaled" ? Image.PreserveAspectFit
                            : map.pictureOptions === "stretched" ? Image.Stretch
                            : map.pictureOptions === "centered" ? Image.Pad
                            : map.pictureOptions === "wallpaper" ? Image.Tile
                            : Image.PreserveAspectCrop
                    smooth: true
                    mipmap: true
                    visible: status === Image.Ready
                }
            }

            // A window, plain, as Fedora Glass draws windows (or GNOME, when it is off).
            Item {
                id: win
                readonly property var r: map.geo.win
                readonly property real head: 46
                x: r.x; y: r.y; width: r.w; height: r.h
                RectangularShadow {
                    anchors.fill: parent
                    radius: map.winRadius
                    offset.y: 10
                    blur: 44
                    color: "#66000000"
                }
                MapGlass {
                    width: win.width; height: win.head
                    backdrop: backdrop
                    sx: win.x; sy: win.y
                    r: map.winRadius
                    roundBottom: false
                    blurPx: map.glassWindows ? map.frostBlur : 0
                    fill: map.glassWindows ? map.appSurf.chrome : Theme.alpha(map.appSurf.chrome, 1)
                }
                MapGlass {
                    y: win.head
                    width: win.width; height: win.height - win.head
                    backdrop: backdrop
                    sx: win.x; sy: win.y + win.head
                    r: map.winRadius
                    roundTop: false
                    blurPx: map.glassWindows ? map.frostBlur : 0
                    fill: map.glassWindows ? map.appSurf.window : Theme.alpha(map.appSurf.window, 1)
                }
                Rectangle {   // the header's bottom edge
                    y: win.head
                    width: win.width
                    height: scene.px
                    color: map.appSurf.edge
                }
                Item {   // what is in it, sketched (a sidebar, a title, lines, a card), so it reads as an app
                    id: sketch
                    y: win.head
                    width: win.width
                    height: win.height - win.head
                    clip: true
                    readonly property color ink: Theme.alpha(map.appSurf.fg, 0.10)
                    readonly property real side: Math.round(width * 0.28)
                    Rectangle {
                        width: sketch.side
                        height: parent.height
                        color: Theme.alpha(map.appSurf.fg, 0.04)
                        bottomLeftRadius: map.winRadius
                    }
                    Column {
                        x: 18; y: 22
                        spacing: 16
                        Repeater {
                            model: [0.9, 0.62, 0.74, 0.55, 0.68]
                            Rectangle {
                                required property real modelData
                                required property int index
                                width: (sketch.side - 36) * modelData
                                height: 12; radius: 6
                                color: index === 0 ? Theme.alpha(Theme.accentBase, 0.45) : sketch.ink
                            }
                        }
                    }
                    Column {
                        x: sketch.side + 28; y: 24
                        width: sketch.width - sketch.side - 56
                        spacing: 14
                        Rectangle { width: parent.width * 0.46; height: 22; radius: 11; color: Theme.alpha(map.appSurf.fg, 0.16) }
                        Repeater {
                            model: [0.94, 0.8, 0.88]
                            Rectangle { required property real modelData; width: parent.width * modelData; height: 12; radius: 6; color: sketch.ink }
                        }
                        Item { width: 1; height: 6 }
                        Rectangle { width: parent.width; height: Math.max(120, sketch.height - y - 52); radius: 16; color: Theme.alpha(map.appSurf.fg, 0.05) }
                    }
                }
                Rectangle {   // the window's edge
                    anchors.fill: parent
                    radius: map.winRadius
                    color: "transparent"
                    border.width: scene.px * Theme.hairline
                    border.color: map.appSurf.edge
                }
                // Window buttons, where GNOME puts them.
                Repeater {
                    model: {
                        var parts = map.buttonLayout.split(":"), out = []
                        function side(s, right) {
                            var names = (s || "").split(",").filter(function(n) { return n === "close" || n === "minimize" || n === "maximize" })
                            for (var i = 0; i < names.length; i++)
                                out.push({ name: names[i], right: right, i: right ? names.length - 1 - i : i })
                        }
                        side(parts[0], false); side(parts[1], true)
                        return out
                    }
                    Rectangle {
                        required property var modelData
                        width: 24; height: 24; radius: 12
                        y: (win.head - height) / 2
                        x: modelData.right ? win.width - 11 - 24 - modelData.i * 30 : 11 + modelData.i * 30
                        color: Theme.alpha(map.appSurf.fg, 0.10)
                        Icon {
                            anchors.centerIn: parent
                            name: parent.modelData.name === "close" ? "x" : (parent.modelData.name === "minimize" ? "minus" : "square")
                            size: parent.modelData.name === "maximize" ? 10 : 14
                            weight: 2.4
                            color: Theme.alpha(map.appSurf.fg, 0.85)
                        }
                    }
                }
            }

            // Where Deja Window will open the window next time, while it is pointed at.
            Rectangle {
                id: ghost
                readonly property var r: map.geo.ghost
                visible: map.hoverModule === "deja-window" && !!map.geo.spots["deja-window"]
                x: r.x; y: r.y; width: r.w; height: r.h
                radius: map.winRadius
                color: Theme.alpha(Theme.accentBase, 0.12)
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: Theme.alpha("#ffffff", 0.9)
                        strokeWidth: 1.6 * scene.px
                        strokeStyle: ShapePath.DashLine
                        dashPattern: [4, 3]
                        fillColor: "transparent"
                        PathRectangle { x: 0; y: 0; width: ghost.width; height: ghost.height; radius: map.winRadius }
                    }
                }
            }

            // Spawn's menu, while Spawn is pointed at: its own size, colours and corners, with
            // Fedora Glass behind it when glass menus are on.
            Item {
                id: spawnMenu
                readonly property var r: map.geo.menu
                visible: map.hoverModule === "spawn" && r !== null
                x: r ? r.x : 0; y: r ? r.y : 0; width: r ? r.w : 0; height: r ? r.h : 0
                readonly property real rad: map.num(map.val("spawn", "menu-border-radius"), 12)
                readonly property color ink: map.css(map.val("spawn", "menu-foreground-color"), map.panelInk)
                RectangularShadow { anchors.fill: parent; radius: spawnMenu.rad; offset.y: 8; blur: 32; color: "#59000000" }
                MapGlass {
                    anchors.fill: parent
                    backdrop: backdrop
                    sx: spawnMenu.x; sy: spawnMenu.y
                    r: spawnMenu.rad
                    blurPx: map.glassMenus ? map.frostBlur : 0
                    fill: {
                        var c = map.css(map.val("spawn", "menu-background-color"), map.shellSurf.popover)
                        return map.glassMenus ? c : Theme.alpha(c, Math.max(c.a, 0.96))
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    radius: spawnMenu.rad
                    color: "transparent"
                    border.width: scene.px * Theme.hairline
                    border.color: map.shellSurf.edge
                }
                Column {   // pinned apps
                    x: 16; y: 18
                    spacing: 14
                    Repeater {
                        model: [0.55, 0.72, 0.48, 0.64, 0.58, 0.42, 0.66, 0.5, 0.6]
                        Row {
                            required property real modelData
                            spacing: 12
                            Rectangle { width: 32; height: 32; radius: 8; color: Theme.alpha(spawnMenu.ink, 0.22) }
                            Rectangle { y: 11; width: 300 * modelData; height: 10; radius: 5; color: Theme.alpha(spawnMenu.ink, 0.42) }
                        }
                    }
                }
                Column {   // shortcuts
                    x: spawnMenu.width - map.num(map.val("spawn", "right-panel-width"), 205) - 4
                    y: 18
                    spacing: 16
                    Rectangle { width: 44; height: 44; radius: 22; color: Theme.alpha(spawnMenu.ink, 0.25) }
                    Repeater {
                        model: [0.7, 0.5, 0.62, 0.45, 0.58]
                        Rectangle { required property real modelData; width: 170 * modelData; height: 10; radius: 5; color: Theme.alpha(spawnMenu.ink, 0.34) }
                    }
                }
                Rectangle {   // the search entry, at the bottom
                    x: 16; y: spawnMenu.height - 16 - height
                    width: spawnMenu.width - 32; height: 36
                    radius: 18
                    color: Theme.alpha(spawnMenu.ink, 0.10)
                    border.width: scene.px * Theme.hairline
                    border.color: Theme.alpha(spawnMenu.ink, 0.16)
                }
            }

            // Clipperino's history, while Clipperino is pointed at.
            Item {
                id: clipMenu
                readonly property var r: map.geo.clip
                visible: map.hoverModule === "clipperino" && r !== null
                x: r ? r.x : 0; y: r ? r.y : 0; width: r ? r.w : 0; height: r ? r.h : 0
                readonly property real rad: map.glassMenus ? map.fgRadius : 12
                RectangularShadow { anchors.fill: parent; radius: clipMenu.rad; offset.y: 8; blur: 32; color: "#59000000" }
                MapGlass {
                    anchors.fill: parent
                    backdrop: backdrop
                    sx: clipMenu.x; sy: clipMenu.y
                    r: clipMenu.rad
                    blurPx: map.glassMenus ? map.frostBlur : 0
                    fill: map.glassMenus ? map.shellSurf.popover : Theme.alpha(map.shellSurf.popover, 1)
                }
                Rectangle {
                    anchors.fill: parent
                    radius: clipMenu.rad
                    color: "transparent"
                    border.width: scene.px * Theme.hairline
                    border.color: map.shellSurf.edge
                }
                Rectangle {
                    x: 16; y: 16; width: clipMenu.width - 32; height: 34; radius: 17
                    color: Theme.alpha(map.panelInk, 0.08)
                }
                Column {
                    x: 12; y: 64
                    spacing: 6
                    Repeater {
                        model: [0.85, 0.62, 0.74, 0.5, 0.68, 0.44, 0.6, 0.52]
                        Rectangle {
                            required property real modelData
                            required property int index
                            width: clipMenu.width - 24; height: 42; radius: 10
                            color: index === 0 ? Theme.alpha(map.panelInk, 0.12) : "transparent"
                            Rectangle { x: 14; y: 16; width: (parent.width - 40) * parent.modelData; height: 10; radius: 5; color: Theme.alpha(map.panelInk, 0.42) }
                        }
                    }
                }
            }

            // The panel: Dash to Panel where it really is, or GNOME's top bar when it is off.
            Item {
                id: panel
                readonly property var rect: map.geo.P
                x: rect.x; y: rect.y; width: rect.w; height: rect.h
                MapGlass {
                    anchors.fill: parent
                    backdrop: backdrop
                    sx: panel.x; sy: panel.y
                    r: panel.rect.rad
                    blurPx: map.glassPanel ? map.frostBlur : 0
                    fill: map.panelFill
                }
                Rectangle {   // Fedora Glass's rim of light, on the edge that faces the desktop
                    visible: map.glassPanel && !map.fgReduce
                    readonly property bool v: map.geo.vertical
                    x: !v ? 0 : (map.geo.edge === "LEFT" ? parent.width - scene.px : 0)
                    y: v ? 0 : (map.geo.edge === "TOP" ? parent.height - scene.px : 0)
                    width: v ? scene.px : parent.width
                    height: v ? parent.height : scene.px
                    gradient: Gradient {
                        orientation: parent.v ? Gradient.Vertical : Gradient.Horizontal
                        GradientStop { position: 0; color: "#00ffffff" }
                        GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.10 + 0.32 * map.rim) }
                        GradientStop { position: 1; color: "#00ffffff" }
                    }
                }
            }
            Repeater {
                model: map.geo.items
                Item {
                    id: part
                    required property var modelData
                    readonly property var r: modelData.r
                    readonly property string kind: modelData.kind
                    x: r.x; y: r.y; width: r.w; height: r.h

                    Rectangle {   // a module that is off: where its part would be
                        visible: part.kind === "slot"
                        anchors.fill: parent
                        radius: part.modelData.rad !== undefined ? Math.max(part.modelData.rad, 6) : Math.min(width, height) * 0.25
                        color: Theme.alpha(map.panelInk, 0.06)
                        Shape {
                            anchors.fill: parent
                            preferredRendererType: Shape.CurveRenderer
                            ShapePath {
                                strokeColor: Theme.alpha(map.panelInk, 0.55)
                                strokeWidth: 1.2 * scene.px
                                strokeStyle: ShapePath.DashLine
                                dashPattern: [3, 2.5]
                                fillColor: "transparent"
                                PathRectangle {
                                    x: 0.6 * scene.px; y: 0.6 * scene.px
                                    width: part.width - 1.2 * scene.px; height: part.height - 1.2 * scene.px
                                    radius: part.modelData.rad !== undefined ? Math.max(part.modelData.rad, 6) : Math.min(part.width, part.height) * 0.25
                                }
                            }
                        }
                    }

                    Shape {   // Spawn's button
                        id: spawnGlyph
                        visible: part.kind === "spawn"
                        readonly property real s: part.modelData.size || 24
                        width: s; height: s
                        anchors.centerIn: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            fillColor: map.panelInk; strokeColor: "transparent"
                            scale: Qt.size(spawnGlyph.s / 24, spawnGlyph.s / 24)
                            PathSvg { path: part.kind === "spawn" ? Glyphs.modules["spawn"].white : "" }
                        }
                        ShapePath {
                            fillColor: Theme.alpha(map.panelInk, 0.65); strokeColor: "transparent"
                            scale: Qt.size(spawnGlyph.s / 24, spawnGlyph.s / 24)
                            PathSvg { path: part.kind === "spawn" ? Glyphs.modules["spawn"].dim : "" }
                        }
                    }

                    Item {   // an app in the taskbar, with Dash to Panel's running dots
                        visible: part.kind === "app"
                        anchors.fill: parent
                        Rectangle {
                            readonly property real s: part.modelData.size || 24
                            width: s; height: s
                            anchors.centerIn: parent
                            radius: s * 0.24
                            gradient: Gradient {
                                GradientStop { position: 0; color: Qt.lighter(part.modelData.color || "#888888", 1.15) }
                                GradientStop { position: 1; color: Qt.darker(part.modelData.color || "#888888", 1.12) }
                            }
                            Rectangle { anchors.centerIn: parent; width: parent.width * 0.42; height: width; radius: width / 2; color: "#59ffffff" }
                        }
                        Grid {
                            readonly property string pos: part.modelData.dotPos || "BOTTOM"
                            readonly property real d: part.modelData.dot || 3
                            columns: pos === "LEFT" || pos === "RIGHT" ? 1 : 4
                            spacing: d * 0.8
                            x: pos === "LEFT" ? 2 : pos === "RIGHT" ? parent.width - width - 2 : (parent.width - width) / 2
                            y: pos === "TOP" ? 2 : pos === "BOTTOM" ? parent.height - height - 2 : (parent.height - height) / 2
                            Repeater {
                                model: part.modelData.dots || 0
                                Rectangle {
                                    required property int index
                                    width: parent.d; height: parent.d; radius: parent.d / 2
                                    color: part.modelData.focused ? part.modelData.dotOn : part.modelData.dotOff
                                }
                            }
                        }
                    }

                    Grid {   // Tray Icons: app icons, at its size and spacing
                        visible: part.kind === "tray"
                        anchors.centerIn: parent
                        columns: map.geo.vertical ? 1 : 8
                        spacing: part.modelData.spacing || 6
                        Repeater {
                            model: part.kind === "tray" ? part.modelData.glyphs : []
                            Icon {
                                required property string modelData
                                name: modelData
                                size: part.modelData.size || 18
                                weight: 2.2
                                color: Theme.alpha(map.panelInk, 0.92)
                            }
                        }
                    }

                    Shape {   // Wheelguard, Clipperino, Extension List, SoundMix: their icons
                        id: indGlyph
                        visible: part.kind === "indicator"
                        readonly property var g: part.kind === "indicator" ? Glyphs.modules[part.modelData.id] : null
                        width: 16; height: 16
                        anchors.centerIn: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            fillColor: map.panelInk; strokeColor: "transparent"
                            scale: Qt.size(16 / 24, 16 / 24)
                            PathSvg { path: indGlyph.g ? indGlyph.g.white : "" }
                        }
                        ShapePath {
                            fillColor: map.panelInk; strokeColor: "transparent"; fillRule: ShapePath.OddEvenFill
                            scale: Qt.size(16 / 24, 16 / 24)
                            PathSvg { path: indGlyph.g ? indGlyph.g.white_evenodd : "" }
                        }
                        ShapePath {   // SoundMix's slider tracks
                            fillColor: Theme.alpha(map.panelInk, 0.45); strokeColor: "transparent"
                            scale: Qt.size(16 / 24, 16 / 24)
                            PathSvg { path: indGlyph.g ? indGlyph.g.dim : "" }
                        }
                    }

                    Text {   // the clock
                        visible: part.kind === "clock"
                        anchors.fill: parent
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        text: map.geo.vertical ? "14\n32" : "14:32"
                        textFormat: Text.PlainText
                        lineHeight: 0.9
                        color: map.panelInk
                        font.family: Theme.fontFamily
                        font.pixelSize: 15
                        font.weight: Theme.semibold
                        font.features: { "tnum": 1 }
                    }

                    Grid {   // the system menu
                        visible: part.kind === "system"
                        anchors.centerIn: parent
                        columns: map.geo.vertical ? 1 : 3
                        spacing: 6
                        Repeater {
                            model: part.kind === "system" ? ["wifi", "volume-2", "battery-full"] : []
                            Icon { required property string modelData; name: modelData; size: 16; weight: 2.2; color: Theme.alpha(map.panelInk, 0.92) }
                        }
                    }
                }
            }

            // Spotlight: everything but the lit parts dims; a ring marks them (the focus colour
            // when the keyboard is on the map).
            Shape {
                anchors.fill: parent
                opacity: map.lit.length ? 1 : 0
                visible: opacity > 0
                preferredRendererType: Shape.CurveRenderer
                Behavior on opacity { NumberAnimation { duration: Theme.base } }
                ShapePath {
                    fillColor: Theme.dark ? "#73000000" : "#59000000"
                    strokeColor: "transparent"
                    fillRule: ShapePath.OddEvenFill
                    PathSvg { path: "M0 0 H" + map.sw + " V" + map.sh + " H0 Z" + map.holes(3 * scene.px) }
                }
                ShapePath {
                    fillColor: "transparent"
                    strokeColor: map.activeFocus ? Theme.focusRing : "#ffffff"
                    strokeWidth: 2 * scene.px
                    PathSvg { path: map.holes(3 * scene.px) }
                }
            }
        }
    }
    readonly property var lit: hoverModule !== "" && geo.spots[hoverModule] ? geo.spots[hoverModule] : []
    function holes(pad) {
        var d = ""
        for (var i = 0; i < lit.length; i++) {
            var r = lit[i]
            var rad = (r === geo.win || r.ghost) ? winRadius : (r === geo.P ? Math.max(geo.P.rad, 5 / Math.max(k, 0.01)) : 5 / Math.max(k, 0.01))
            // Kept inside the screen, so a ring on a part at the edge is whole.
            var e = 1.5 / Math.max(k, 0.01)
            var x0 = Math.max(e, r.x - pad), y0 = Math.max(e, r.y - pad)
            var x1 = Math.min(sw - e, r.x + r.w + pad), y1 = Math.min(sh - e, r.y + r.h + pad)
            d += " " + rr(x0, y0, x1 - x0, y1 - y0, rad + pad)
        }
        return d
    }
    function rr(x, y, w, h, r) {
        r = Math.min(r, w / 2, h / 2)
        return "M" + (x + r) + " " + y + " H" + (x + w - r) + " A" + r + " " + r + " 0 0 1 " + (x + w) + " " + (y + r)
             + " V" + (y + h - r) + " A" + r + " " + r + " 0 0 1 " + (x + w - r) + " " + (y + h)
             + " H" + (x + r) + " A" + r + " " + r + " 0 0 1 " + x + " " + (y + h - r)
             + " V" + (y + r) + " A" + r + " " + r + " 0 0 1 " + (x + r) + " " + y + " Z"
    }

    // ---- labels ----------------------------------------------------------------------------------
    readonly property color chipBg: Theme.alpha(Theme.floating, 0.94)
    readonly property color chipInk: Theme.fg
    readonly property color chipHalo: Theme.alpha(Theme.floating, 0.65)
    Item {
        width: map.width
        height: map.pictureH
        Repeater {
            model: map.chips.ok ? map.chips.list : []
            Item {
                id: chip
                required property var modelData
                readonly property bool lit: modelData.group ? modelData.group.indexOf(map.hoverModule) >= 0 : map.hoverModule === modelData.id
                opacity: map.chipsRest || lit ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.fast } }
                Shape {
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: map.chipHalo; strokeWidth: 3; fillColor: "transparent"
                        capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                        PathPolyline { path: chip.modelData.pts }
                    }
                    ShapePath {
                        strokeColor: map.chipInk; strokeWidth: 1; fillColor: "transparent"
                        capStyle: ShapePath.FlatCap; joinStyle: ShapePath.RoundJoin
                        PathPolyline { path: chip.modelData.pts }
                    }
                }
                Repeater {   // where the line meets the part (both ends of a group's bracket)
                    model: chip.modelData.ends || [chip.modelData.pts[0]]
                    Rectangle {
                        required property var modelData
                        x: modelData.x - 2.5; y: modelData.y - 2.5
                        width: 5; height: 5; radius: 2.5
                        color: map.chipInk
                        border.width: Theme.hairline
                        border.color: map.chipHalo
                    }
                }
                Rectangle {
                    x: chip.modelData.x; y: chip.modelData.y
                    width: chip.modelData.w; height: chip.modelData.h
                    radius: height / 2
                    color: map.chipBg
                    border.width: chip.lit ? 1.5 : Theme.hairline
                    border.color: chip.lit ? (map.activeFocus ? Theme.focusRing : map.chipInk) : Theme.glassEdge
                    ModuleIcon {
                        id: chipIcon
                        visible: chip.modelData.icon && !chip.modelData.group
                        x: 3
                        anchors.verticalCenter: parent.verticalCenter
                        size: parent.height - 6
                        module: Store.module(chip.modelData.id)
                        muted: chip.modelData.st === "off"
                    }
                    Item {   // a group: its modules' icons, overlapping; the one pointed at stands out
                        id: groupIcons
                        visible: chip.modelData.icon && !!chip.modelData.group
                        x: 3
                        width: chip.modelData.iconW || 0
                        height: parent.height - 6
                        anchors.verticalCenter: parent.verticalCenter
                        Repeater {
                            model: chip.modelData.group || []
                            Rectangle {
                                required property string modelData
                                required property int index
                                readonly property bool on: map.hoverModule === modelData
                                x: index * (groupIcons.height - 4) - 1.5
                                y: -1.5
                                z: on ? 10 : -index
                                width: groupIcons.height + 3; height: width; radius: width * 0.3
                                color: map.chipBg
                                opacity: map.hoverModule === "" || on || chip.modelData.group.indexOf(map.hoverModule) < 0 ? 1 : 0.4
                                ModuleIcon {
                                    anchors.centerIn: parent
                                    size: groupIcons.height
                                    module: Store.module(parent.modelData)
                                    muted: map.mstate(parent.modelData) === "off"
                                }
                            }
                        }
                    }
                    Text {
                        id: chipWords
                        x: !chip.modelData.icon ? 9 : chip.modelData.group ? groupIcons.x + groupIcons.width + 6 : chipIcon.x + chipIcon.width + 5
                        anchors.verticalCenter: parent.verticalCenter
                        text: chip.modelData.text
                        textFormat: Text.PlainText
                        color: chip.modelData.st === "off" ? Theme.fgDim : map.chipInk
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.captionSize
                        font.weight: Theme.semibold
                    }
                    Icon {   // a problem, as a symbol as well as a colour
                        readonly property string p: {
                            if (!chip.modelData.group || map.hoverModule !== "" && chip.modelData.group.indexOf(map.hoverModule) >= 0) return map.problem(chip.modelData.id)
                            for (var i = 0; i < chip.modelData.group.length; i++) if (map.problem(chip.modelData.group[i]) !== "") return map.problem(chip.modelData.group[i])
                            return ""
                        }
                        visible: p !== ""
                        x: chipWords.x + chipWords.implicitWidth + 4
                        anchors.verticalCenter: parent.verticalCenter
                        name: p === "error" ? "circle-alert" : (p === "needs-relogin" ? "log-out" : "triangle-alert")
                        size: Theme.captionSize + 2
                        weight: 2.4
                        color: p === "error" ? Theme.danger : Theme.warning
                    }
                }
            }
        }
    }

    // Problems are marked where they happen: a badge on the module's part of the desktop.
    Repeater {
        model: Store.modules
        Rectangle {
            required property var modelData
            readonly property string p: map.problem(modelData.id)
            readonly property var s: map.geo.spots[modelData.id]
            readonly property var r: s && s.length ? (modelData.id === "fedora-glass" && map.glassPanel ? map.geo.mid : s[0]) : null
            visible: p !== "" && r !== null
            width: 18; height: 18; radius: 9
            x: r ? Math.min(map.width - width - 4, (r.x + r.w) * map.k - width / 2) : 0
            y: r ? Math.max(4, Math.min(map.pictureH - height - 4, r.y * map.k - height / 2)) : 0
            color: p === "error" ? Theme.dangerFill : Theme.warningFill
            border.width: 2
            border.color: Theme.card
            Rectangle { x: 8; y: 4; width: 2; height: 6; radius: 1; color: parent.p === "error" ? "#ffffff" : Theme.warningGlyph }
            Rectangle { x: 8; y: 11.5; width: 2; height: 2; radius: 1; color: parent.p === "error" ? "#ffffff" : Theme.warningGlyph }
        }
    }

    // ---- the caption bar: what the lit part is, or how to use the map ---------------------------
    Item {
        id: bar
        y: map.pictureH
        width: map.width
        height: map.barH
        readonly property string mid: map.hoverModule
        readonly property var mod: mid !== "" ? Store.module(mid) : null
        readonly property string st: mid !== "" ? map.mstate(mid) : ""
        Rectangle { width: parent.width; height: Theme.hairline; color: Theme.divider }
        Item {
            anchors.fill: parent
            visible: !bar.mod
            Icon {
                id: hintIcon
                x: Theme.s4
                anchors.verticalCenter: parent.verticalCenter
                name: "mouse-pointer-click"
                size: 15
                color: Theme.fgDim
            }
            Label {
                anchors.left: hintIcon.right
                anchors.leftMargin: Theme.s2
                anchors.right: parent.right
                anchors.rightMargin: Theme.s4
                anchors.verticalCenter: parent.verticalCenter
                role: "caption"
                dim: true
                wrapMode: map.barTwoLines ? Text.Wrap : Text.NoWrap
                maximumLineCount: map.barTwoLines ? 4 : 1
                elide: Text.ElideRight
                text: map.legendOnLeft ? qsTr("Point at a part, or at a module on the left, to see what it does. Click to change it.")
                                       : qsTr("Point at a part, or at a module below, to see what it does. Click to change it.")
            }
        }
        Item {
            anchors.fill: parent
            visible: !!bar.mod
            ModuleIcon {
                id: barIcon
                x: Theme.s4
                anchors.verticalCenter: map.barTwoLines ? barName.verticalCenter : parent.verticalCenter
                size: 24
                module: bar.mod
                muted: bar.st === "off" || bar.st === "not-installed"
            }
            Label {
                id: barName
                anchors.left: barIcon.right
                anchors.leftMargin: Theme.s3
                anchors.verticalCenter: map.barTwoLines ? undefined : parent.verticalCenter
                y: Theme.s3
                text: bar.mod ? bar.mod.name : ""
                strong: true
                wrapMode: Text.NoWrap
            }
            StatusLine {
                id: barState
                anchors.left: barName.right
                anchors.leftMargin: Theme.s2
                anchors.verticalCenter: barName.verticalCenter
                visible: bar.st !== "" && bar.st !== "on"
                status: bar.st || "on"
                compact: true
            }
            Label {
                anchors.left: map.barTwoLines ? barName.left : barState.visible ? barState.right : barName.right
                anchors.leftMargin: map.barTwoLines ? 0 : Theme.s3
                anchors.right: map.barTwoLines ? parent.right : barEnd.left
                anchors.rightMargin: map.barTwoLines ? Theme.s4 : Theme.s3
                anchors.verticalCenter: map.barTwoLines ? undefined : parent.verticalCenter
                anchors.top: map.barTwoLines ? barName.bottom : undefined
                text: bar.mid !== "" ? map.describe(bar.mid) : ""
                dim: true
                wrapMode: map.barTwoLines ? Text.Wrap : Text.NoWrap
                maximumLineCount: map.barTwoLines ? 2 : 1
                elide: Text.ElideRight
            }
            Row {
                id: barEnd
                anchors.right: parent.right
                anchors.rightMargin: Theme.s4
                anchors.verticalCenter: map.barTwoLines ? barName.verticalCenter : parent.verticalCenter
                // On one line with the name, only where it fits: the pointer and the Enter key say it too.
                opacity: !map.barTwoLines || barIcon.x + barIcon.width + Theme.s3 + barName.width
                         + (barState.visible ? Theme.s2 + barState.width : 0) + Theme.s3 + width + Theme.s4 <= bar.width ? 1 : 0
                spacing: Theme.s1 + 2
                Keycap { visible: map.activeFocus; text: qsTr("Enter"); anchors.verticalCenter: parent.verticalCenter }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    text: map.activeFocus ? qsTr("opens it") : qsTr("Click to open")
                    role: "caption"
                    dim: true
                    wrapMode: Text.NoWrap
                }
            }
        }
    }

    // The card's edge.
    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        color: "transparent"
        border.width: Theme.hairline
        border.color: Theme.edge
    }

    // ---- keyboard and screen readers: each part is a named button; the arrow keys move -----------
    property int cur: 0
    Repeater {
        model: map.regions
        Item {
            required property var modelData
            required property int index
            readonly property var r: modelData.r
            x: r.x * map.k; y: r.y * map.k
            width: Math.max(8, r.w * map.k); height: Math.max(8, r.h * map.k)
            objectName: "mapPart-" + modelData.id
            focus: index === map.cur
            Accessible.role: Accessible.Button
            Accessible.name: {
                var m = Store.module(modelData.id), st = map.mstate(modelData.id)
                return m.name + ", " + map.roles[modelData.id].toLowerCase() + ", " + (map.stateWords[st] || qsTr("on"))
            }
            Accessible.description: map.describe(modelData.id)
            Accessible.onPressAction: map.activated(modelData.id)
            onActiveFocusChanged: if (activeFocus) map.hovered(modelData.id)
        }
    }
    onActiveFocusChanged: if (!activeFocus) hovered("")
    function step(d) {
        var n = regions.length
        if (n) cur = Math.max(0, Math.min(n - 1, cur + d))
    }
    Keys.onLeftPressed: step(-1)
    Keys.onUpPressed: step(-1)
    Keys.onRightPressed: step(1)
    Keys.onDownPressed: step(1)
    Keys.onPressed: function(e) {
        if (e.key === Qt.Key_Home) { cur = 0; e.accepted = true }
        else if (e.key === Qt.Key_End) { cur = Math.max(0, regions.length - 1); e.accepted = true }
    }
    Keys.onReturnPressed: if (regions[cur]) activated(regions[cur].id)
    Keys.onEnterPressed: if (regions[cur]) activated(regions[cur].id)
    Keys.onSpacePressed: if (regions[cur]) activated(regions[cur].id)

    MouseArea {
        width: map.width
        height: map.pictureH + map.barH
        hoverEnabled: true
        cursorShape: (mouseY > map.pictureH ? bar.mod !== null : map.hit(mouseX, mouseY) !== "") ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPositionChanged: if (mouseY <= map.pictureH) map.hovered(map.hit(mouseX, mouseY))
        onExited: map.hovered("")
        onClicked: {
            var id = mouseY > map.pictureH ? map.hoverModule : map.hit(mouseX, mouseY)
            if (id) map.activated(id)
        }
    }
}
