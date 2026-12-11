.pragma library
// GVariant text (what `gsettings get` prints and GLib.Variant.parse reads), for the types of
// Elite's structured settings. Parsing is led by the setting's type, as GLib's is, so "[]" and
// "{'PLANK': 1}" read as the type the schema says. The app still checks with GLib before writing
// (GLib.Variant.parse in the bridge); this copy lets the sheet say what is wrong while you type.
//
// Values in JavaScript: b -> boolean; y n q i u x t h d -> number; s o g -> string;
// arrays and tuples -> arrays; a{KV} -> an array of [key, value] pairs, in order.
//
// parse(type, text) -> { ok, value } or { ok: false, error, line, column }
// print(type, value) -> text, in GLib's style: 'single quotes', {'key': value}, (x,) for one.

var INT = {
    y: [0, 255], n: [-32768, 32767], q: [0, 65535], i: [-2147483648, 2147483647],
    u: [0, 4294967295], h: [-2147483648, 2147483647],
    x: [-9007199254740991, 9007199254740991], t: [0, 9007199254740991]
}
var KEYWORDS = { "boolean": "b", "byte": "y", "int16": "n", "uint16": "q", "int32": "i", "uint32": "u",
                 "int64": "x", "uint64": "t", "handle": "h", "double": "d", "objectpath": "o", "signature": "g" }

// The end of the single complete type that starts at i.
function typeEnd(t, i) {
    var c = t.charAt(i)
    if (c === "a" || c === "m") return typeEnd(t, i + 1)
    if (c === "(" || c === "{") {
        var close = c === "(" ? ")" : "}"
        i++
        while (t.charAt(i) !== close) {
            if (i >= t.length) throw new Error("bad type " + t)
            i = typeEnd(t, i)
        }
        return i + 1
    }
    if ("bynqiuxthdsogv".indexOf(c) >= 0) return i + 1
    throw new Error("bad type " + t)
}
// The complete types inside a tuple or dict entry type "(...)" or "{..}".
function members(t) {
    var out = [], i = 1
    while (i < t.length - 1) { var e = typeEnd(t, i); out.push(t.substring(i, e)); i = e }
    return out
}
function describeType(t) {
    var c = t.charAt(0)
    if (c === "b") return "true or false"
    if (INT[c]) return INT[c][0] === 0 ? (INT[c][1] > 65535 ? "a whole number, 0 or more" : "a whole number from 0 to " + INT[c][1]) : "a whole number"
    if (c === "d") return "a number"
    if (c === "s" || c === "o" || c === "g") return "text in quotes"
    if (c === "a" && t.charAt(1) === "{") return "a list in { }"
    if (c === "a") return "a list in [ ]"
    if (c === "(") return "values in ( )"
    return t
}

function Parser(text) { this.s = text; this.i = 0 }
Parser.prototype.fail = function(msg, at) {
    var e = new Error(msg)
    e.at = at === undefined ? this.i : at
    throw e
}
Parser.prototype.ws = function() {
    while (this.i < this.s.length && " \t\r\n".indexOf(this.s.charAt(this.i)) >= 0) this.i++
}
Parser.prototype.peek = function() { this.ws(); return this.s.charAt(this.i) }
Parser.prototype.eat = function(ch) {
    if (this.peek() !== ch) return false
    this.i++
    return true
}
Parser.prototype.expect = function(ch, what) {
    if (!this.eat(ch)) this.fail(this.i >= this.s.length ? "The text ends early: “" + ch + "” is missing" + (what ? " " + what : "")
                                                         : "Expected “" + ch + "”" + (what ? " " + what : ""))
}
Parser.prototype.word = function() {
    this.ws()
    var m = /^[A-Za-z_][A-Za-z0-9_]*/.exec(this.s.substring(this.i))
    return m ? m[0] : ""
}
// "@as", "uint32 5": a type written in front of a value must be the setting's own.
Parser.prototype.annotation = function(t) {
    this.ws()
    if (this.s.charAt(this.i) === "@") {
        var start = this.i + 1, j = start
        try { j = typeEnd(this.s, start) } catch (e) { this.fail("That type isn't one GLib knows", start) }
        var given = this.s.substring(start, j)
        if (given !== t) this.fail("This setting holds " + t + ", not " + given, start)
        this.i = j
        return
    }
    var w = this.word()
    if (KEYWORDS[w] !== undefined) {
        if (KEYWORDS[w] !== t) this.fail("This value has to be " + describeType(t))
        this.i += w.length
    }
}
Parser.prototype.value = function(t) {
    this.annotation(t)
    var c = t.charAt(0), at
    this.ws()
    at = this.i
    if (c === "b") {
        var w = this.word()
        if (w === "true" || w === "false") { this.i += w.length; return w === "true" }
        this.fail("Expected true or false")
    }
    if (INT[c] || c === "d") return this.number(t)
    if (c === "s" || c === "o" || c === "g") return this.string()
    if (c === "a" && t.charAt(1) === "{") {
        var kv = members(t.substring(1)), pairs = [], seen = {}
        this.expect("{", "to start the list")
        if (!this.eat("}")) {
            do {
                if (pairs.length && this.peek() === "}") this.fail("Remove the comma before }")
                this.ws()
                var kat = this.i
                var k = this.value(kv[0])
                this.expect(":", "after " + JSON.stringify(k))
                var v = this.value(kv[1])
                var sk = JSON.stringify(k)
                if (seen[sk]) this.fail("“" + k + "” is in the list twice", kat)
                seen[sk] = true
                pairs.push([k, v])
            } while (this.eat(","))
            this.expect("}", "to end the list")
        }
        return pairs
    }
    if (c === "a") {
        var et = t.substring(1), items = []
        this.expect("[", "to start the list")
        if (!this.eat("]")) {
            do {
                if (items.length && this.peek() === "]") this.fail("Remove the comma before ]")
                items.push(this.value(et))
            } while (this.eat(","))
            this.expect("]", "to end the list")
        }
        return items
    }
    if (c === "(") {
        var ms = members(t), out = []
        this.expect("(", "to start the group")
        for (var n = 0; n < ms.length; n++) {
            out.push(this.value(ms[n]))
            if (n < ms.length - 1) this.expect(",", "between the values")
        }
        if (ms.length === 1) this.expect(",", "after the only value")   // GLib writes (x,)
        this.expect(")", "to end the group")
        return out
    }
    this.fail("This type can't be edited here", at)
}
Parser.prototype.number = function(t) {
    this.ws()
    var rest = this.s.substring(this.i), c = t.charAt(0)
    var m = c === "d" ? /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/.exec(rest)
                      : /^[-+]?(?:0[xX][0-9a-fA-F]+|\d+)/.exec(rest)
    if (!m || m[0] === "-" || m[0] === "+") {
        if (c !== "d" && /^[-+]?\d*\.\d/.test(rest)) this.fail("Use a whole number here")
        this.fail("Expected " + describeType(t))
    }
    var after = rest.charAt(m[0].length)
    if (/[A-Za-z0-9_.]/.test(after)) {
        if (c !== "d" && after === ".") this.fail("Use a whole number here")
        this.fail("Expected " + describeType(t))
    }
    var at = this.i
    this.i += m[0].length
    if (c === "d") return parseFloat(m[0])
    var neg = m[0].charAt(0) === "-", body = m[0].replace(/^[-+]/, ""), v
    if (/^0[xX]/.test(body)) v = parseInt(body.substring(2), 16)
    else if (/^0\d/.test(body)) {
        if (/[89]/.test(body)) this.fail("A number that starts with 0 is read in octal; drop the leading 0", at)
        v = parseInt(body, 8)
    } else v = parseInt(body, 10)
    if (neg) v = -v
    if (v < 0 && INT[c][0] === 0) this.fail("Use a whole number, 0 or more", at)
    if (v < INT[c][0] || v > INT[c][1]) this.fail("Out of range: use " + INT[c][0] + " to " + INT[c][1], at)
    return v
}
Parser.prototype.string = function() {
    this.ws()
    var q = this.s.charAt(this.i), start = this.i
    if (q !== "'" && q !== '"') this.fail("Expected text in quotes")
    this.i++
    var out = ""
    for (;;) {
        if (this.i >= this.s.length) this.fail("This text has no closing quote", start)
        var ch = this.s.charAt(this.i++)
        if (ch === q) return out
        if (ch !== "\\") { out += ch; continue }
        var e = this.s.charAt(this.i++)
        var simple = { "a": "\x07", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v" }
        if (simple[e] !== undefined) out += simple[e]
        else if (e === "u" || e === "U") {
            var len = e === "u" ? 4 : 8, hex = this.s.substring(this.i, this.i + len)
            if (!new RegExp("^[0-9a-fA-F]{" + len + "}$").test(hex)) this.fail("\\" + e + " needs " + len + " hex digits", this.i - 2)
            var cp = parseInt(hex, 16)
            if (cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff)) this.fail("That isn't a character", this.i - 2)
            out += String.fromCodePoint(cp)
            this.i += len
        } else if (e === "") this.fail("This text has no closing quote", start)
        else out += e                                   // \\ \' \" and any other character as it is
    }
}

function lineCol(text, at) {
    var before = text.substring(0, at), lines = before.split("\n")
    return { line: lines.length, column: lines[lines.length - 1].length + 1 }
}

function parse(type, text) {
    var p = new Parser(String(text))
    try {
        var v = p.value(type)
        p.ws()
        if (p.i < p.s.length) p.fail("There is more text after the value")
        return { ok: true, value: v }
    } catch (e) {
        if (e.at === undefined) throw e
        var lc = lineCol(p.s, e.at)
        return { ok: false, error: e.message, at: e.at, line: lc.line, column: lc.column }
    }
}

function quote(s) {
    var q = s.indexOf("'") >= 0 && s.indexOf('"') < 0 ? '"' : "'", out = q
    for (var i = 0; i < s.length; i++) {
        var ch = s.charAt(i), code = s.charCodeAt(i)
        if (ch === "\\" || ch === q) out += "\\" + ch
        else if (ch === "\n") out += "\\n"
        else if (ch === "\t") out += "\\t"
        else if (ch === "\r") out += "\\r"
        else if (code < 0x20 || code === 0x7f) out += "\\u" + ("0000" + code.toString(16)).slice(-4)
        else out += ch
    }
    return out + q
}
function number(c, v) {
    if (c !== "d") return String(Math.round(v))
    var s = String(v)
    return /[.eEn]/.test(s) ? s : s + ".0"
}

function print(type, v) {
    var c = type.charAt(0)
    if (c === "b") return v ? "true" : "false"
    if (INT[c] || c === "d") return number(c, v)
    if (c === "s" || c === "o" || c === "g") return quote(String(v))
    if (c === "a" && type.charAt(1) === "{") {
        var kv = members(type.substring(1))
        return "{" + v.map(function(p) { return print(kv[0], p[0]) + ": " + print(kv[1], p[1]) }).join(", ") + "}"
    }
    if (c === "a") {
        var et = type.substring(1)
        return "[" + v.map(function(x) { return print(et, x) }).join(", ") + "]"
    }
    if (c === "(") {
        var ms = members(type)
        var parts = ms.map(function(m, n) { return print(m, v[n]) })
        return "(" + parts.join(", ") + (ms.length === 1 ? ",)" : ")")
    }
    throw new Error("can't print type " + type)
}

// A long value laid out one entry per line, as the sheet's text view shows it.
function pretty(type, v) {
    var c = type.charAt(0)
    if (c === "a" && v.length > 1) {
        var inner = type.charAt(1) === "{"
            ? v.map(function(p) { var kv = members(type.substring(1)); return "  " + print(kv[0], p[0]) + ": " + print(kv[1], p[1]) })
            : v.map(function(x) { return "  " + print(type.substring(1), x) })
        return (type.charAt(1) === "{" ? "{\n" : "[\n") + inner.join(",\n") + (type.charAt(1) === "{" ? "\n}" : "\n]")
    }
    return print(type, v)
}

// The prototype's module data carries GLib text; the store reads it into the bridge's shape.
function read(type, text) {
    var r = parse(type, text)
    return r.ok ? r.value : null
}

// ---- the bridge's shape ------------------------------------------------------------------------
// The bridge passes structured values as plain JSON, what GLib.Variant.unpack() gives through
// json: a dict with string keys is an object, arrays and tuples are arrays, numbers, booleans and
// strings as they are. The type string travels in the row's `type`. Types with a variant (v), a
// maybe (m), a handle (h), 64-bit numbers (x, t) or dict keys that aren't strings have no plain
// form: those come and go as GLib text (Store.variantText, Store.setVariantText).
function hasPlainForm(type) {
    if (!type || /[vmhxt]/.test(type)) return false
    for (var i = 0; i < type.length; i++)
        if (type.charAt(i) === "{" && "sog".indexOf(type.charAt(i + 1)) < 0) return false
    try { return typeEnd(type, 0) === type.length } catch (e) { return false }
}
// A list as QML hands it over: a JS array, or a sequence wrapper (a QVariantList from the bridge,
// or a model's copy of an array), which has a length but isn't an Array.
function isList(x) {
    return Array.isArray(x) || (x !== null && typeof x === "object" && typeof x.length === "number" && !("length" in Object.prototype))
}
function listOf(x) { return Array.isArray(x) ? x : Array.prototype.slice.call(x) }
// Plain JSON -> the form the editor works on (dicts as [key, value] pairs, in order). null when
// the value doesn't have the type's shape.
function fromPlain(type, x) {
    var c = type.charAt(0)
    if (x === null || x === undefined) return null
    if (c === "b") return typeof x === "boolean" ? x : null
    if (INT[c]) return typeof x === "number" && x === Math.floor(x) && x >= INT[c][0] && x <= INT[c][1] ? x : null
    if (c === "d") return typeof x === "number" && isFinite(x) ? x : null
    if (c === "s" || c === "o" || c === "g") return typeof x === "string" ? x : null
    if (c === "a" && type.charAt(1) === "{") {
        if (typeof x !== "object" || isList(x)) return null
        var kv = members(type.substring(1)), pairs = []
        for (var k in x) {
            var v = fromPlain(kv[1], x[k])
            if (v === null) return null
            pairs.push([k, v])
        }
        return pairs
    }
    if (c === "a") {
        if (!isList(x)) return null
        x = listOf(x)
        var out = []
        for (var i = 0; i < x.length; i++) {
            var e = fromPlain(type.substring(1), x[i])
            if (e === null) return null
            out.push(e)
        }
        return out
    }
    if (c === "(") {
        var ms = members(type)
        if (!isList(x) || x.length !== ms.length) return null
        x = listOf(x)
        var tup = []
        for (var j = 0; j < ms.length; j++) {
            var m = fromPlain(ms[j], x[j])
            if (m === null) return null
            tup.push(m)
        }
        return tup
    }
    return null
}
// The editor's form -> plain JSON, for Store.setValue.
function toPlain(type, v) {
    if (v === null || v === undefined) return null
    var c = type.charAt(0)
    if (c === "a" && type.charAt(1) === "{") {
        var kv = members(type.substring(1)), o = {}
        for (var i = 0; i < v.length; i++) o[v[i][0]] = toPlain(kv[1], v[i][1])
        return o
    }
    if (c === "a") return v.map(function(e) { return toPlain(type.substring(1), e) })
    if (c === "(") { var ms = members(type); return v.map(function(e, j) { return toPlain(ms[j], e) }) }
    return v
}
// Dicts are maps: the same entries in another order are the same value (the bridge's dicts
// arrive with their keys sorted). For comparing, never for showing.
function sorted(type, v) {
    if (v === null || v === undefined) return v
    var c = type.charAt(0)
    if (c === "a" && type.charAt(1) === "{") {
        var kv = members(type.substring(1))
        return v.map(function(p) { return [p[0], sorted(kv[1], p[1])] })
                .sort(function(a, b) { return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0 })
    }
    if (c === "a") return v.map(function(e) { return sorted(type.substring(1), e) })
    if (c === "(") { var ms = members(type); return v.map(function(e, j) { return sorted(ms[j], e) }) }
    return v
}
function same(type, a, b) {
    return a !== null && b !== null && a !== undefined && b !== undefined
        && print(type, sorted(type, a)) === print(type, sorted(type, b))
}
// Either shape -> the editor's form: plain JSON for types that have it, GLib text otherwise.
function fromStore(type, x) {
    return hasPlainForm(type) ? fromPlain(type, x) : (typeof x === "string" ? read(type, x) : null)
}

// Dicts: the value for a key, or undefined.
function get(pairs, key) {
    for (var i = 0; i < pairs.length; i++) if (pairs[i][0] === key) return pairs[i][1]
    return undefined
}
