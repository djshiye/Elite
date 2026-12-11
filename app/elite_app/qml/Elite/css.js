.pragma library
// CSS colours as Spawn stores them: rgb(), rgba(), #hex or a few names. Read into numbers for
// the swatch and the controls, written back in Spawn's own style: rgb(r,g,b), or
// rgba(r,g,b,0.160) when it isn't opaque.

var NAMES = { "transparent": [0, 0, 0, 0], "white": [255, 255, 255, 1], "black": [0, 0, 0, 1] }

// -> {r, g, b, a} (0..255, alpha 0..1), or null when it isn't a colour Spawn understands.
function parse(s) {
    s = String(s).trim().toLowerCase()
    if (NAMES[s]) return { r: NAMES[s][0], g: NAMES[s][1], b: NAMES[s][2], a: NAMES[s][3] }
    var m = /^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/.exec(s)
    if (m) {
        var h = m[1]
        if (h.length <= 4) h = h.split("").map(function(c) { return c + c }).join("")
        return { r: parseInt(h.substr(0, 2), 16), g: parseInt(h.substr(2, 2), 16), b: parseInt(h.substr(4, 2), 16),
                 a: h.length === 8 ? parseInt(h.substr(6, 2), 16) / 255 : 1 }
    }
    m = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*(\d*\.?\d+)\s*)?\)$/.exec(s)
    if (!m) return null
    var c = { r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4] }
    if (c.r > 255 || c.g > 255 || c.b > 255 || c.a > 1) return null
    if (s.indexOf("rgba") !== 0 && m[4] !== undefined) return null
    return c
}
function valid(s) { return parse(s) !== null }
// Written in CSS's own notation (rgb(), rgba(), #rgba, #rrggbbaa, transparent), not as a plain #rrggbb.
function isCss(s) { return typeof s === "string" && /^\s*(rgba?\(|transparent\s*$|#([0-9a-f]{4}|[0-9a-f]{8})\s*$)/i.test(s) }
function text(c) {
    if (c.a >= 1) return "rgb(" + c.r + "," + c.g + "," + c.b + ")"
    if (c.a <= 0 && c.r === 0 && c.g === 0 && c.b === 0) return "transparent"
    return "rgba(" + c.r + "," + c.g + "," + c.b + "," + c.a.toFixed(3) + ")"
}
// For Qt: a "#AARRGGBB" string.
function qt(s) {
    var c = typeof s === "string" ? parse(s) : s
    if (!c) return "transparent"
    function h(n) { return ("0" + Math.round(n).toString(16)).slice(-2) }
    return "#" + h(c.a * 255) + h(c.r) + h(c.g) + h(c.b)
}
function hex(c) {
    function h(n) { return ("0" + Math.round(n).toString(16)).slice(-2) }
    return "#" + h(c.r) + h(c.g) + h(c.b)
}
// A short description for the row: "White, 16% opaque", "#F4F5F9", "Transparent".
function words(s) {
    var c = parse(s)
    if (!c) return String(s)
    if (c.a <= 0) return "Transparent"
    var base = c.r === 255 && c.g === 255 && c.b === 255 ? "White" : c.r === 0 && c.g === 0 && c.b === 0 ? "Black" : hex(c).toUpperCase()
    return c.a >= 1 ? base : base + ", " + Math.round(c.a * 100) + "% opaque"
}
