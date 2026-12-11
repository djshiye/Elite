.pragma library
// Menus Elite edits as one list of entries, each a name and a command, in order.
//
// Dash to Panel keeps the extra entries of its right-click menu (the panel's, and the Show Apps
// button's) as JSON text in one key: [{"title": ..., "cmd": ...}]. Two more lists of entries are
// kept as pairs of string lists: the commands, and the names they show under. It shows a pair only
// while both lists are the same length. Elite shows each menu as one setting of kind "menu", in the
// place of its first key, with one editor; a pair's two lists are written together, so they always
// match. Store reads and writes a menu row through read() and writes() below.
//
// A command runs as Dash to Panel runs it: split at each space (no quotes, no shell), its first word
// looked up on the PATH. An entry whose program isn't installed is left out of the menu.
// "TERMINALSETTINGS" is Dash to Panel's word for the terminal chosen in GNOME's settings.

var TERMINAL = "TERMINALSETTINGS"

// Per module, the menus. A pair's key is Elite's name for the menu, not a GSettings key.
var MENUS = {
    "dash-to-panel": [
        { key: "context-menu-entries", json: "context-menu-entries",
          title: qsTr("Right-click menu entries"),
          subtitle: qsTr("In the panel’s right-click menu and the Show Apps button’s") },
        { key: "panel-context-menu", commands: "panel-context-menu-commands", names: "panel-context-menu-titles",
          title: qsTr("More right-click menu entries"),
          subtitle: qsTr("After the entries above, in the same menus") },
        { key: "show-apps-button-context-menu", commands: "show-apps-button-context-menu-commands",
          names: "show-apps-button-context-menu-titles",
          title: qsTr("Show Apps button menu entries"),
          subtitle: qsTr("Only in the Show Apps button’s right-click menu") }
    ]
}

function menusOf(mid) { return MENUS[mid] || [] }

// A module as the bridge describes it, with each menu as one row of kind "menu" in the place of its
// first key, and the second key of a pair left out (it is edited with the first). A menu whose keys
// this version of the extension doesn't have is left as it is.
function shapeModule(m) {
    var menus = menusOf(m.id)
    if (!menus.length || !m.sections) return m
    var byKey = {}
    for (var s = 0; s < m.sections.length; s++)
        for (var r = 0; r < m.sections[s].rows.length; r++) byKey[m.sections[s].rows[r].key] = m.sections[s].rows[r]
    var owner = {}, lead = {}
    for (var i = 0; i < menus.length; i++) {
        var keys = partKeys(menus[i]), all = true
        for (var k = 0; k < keys.length; k++) if (!byKey[keys[k]]) all = false
        if (!all) continue
        for (k = 0; k < keys.length; k++) owner[keys[k]] = menus[i]
        lead[keys[0]] = true
    }
    var dropped = 0
    var sections = m.sections.map(function(sec) {
        var rows = []
        for (var j = 0; j < sec.rows.length; j++) {
            var row = sec.rows[j], menu = owner[row.key]
            if (!menu) rows.push(row)
            else if (lead[row.key]) rows.push(menuRow(menu, byKey, row))
            else dropped++
        }
        return Object.assign({}, sec, { rows: rows })
    })
    var out = Object.assign({}, m, { sections: sections })
    if (typeof m.settingCount === "number") out.settingCount = m.settingCount - dropped
    return out
}
function partKeys(menu) { return menu.json ? [menu.json] : [menu.commands, menu.names] }
function menuRow(menu, byKey, first) {
    var parts = partKeys(menu).map(function(k) { return { key: k, "default": byKey[k]["default"] } })
    var row = { key: menu.key, kind: "menu", json: !!menu.json, title: menu.title, subtitle: menu.subtitle,
                group: first.group, parts: parts }
    row["default"] = read(row, function(k, d) { return d })
    return row
}

// The entries, [[name, command], ...], from the stored values: raw(key, default) gives a part's value.
// Text that isn't a JSON list reads as no entries (Dash to Panel can't read it either); a pair whose
// lists differ in length shows every entry, the missing halves empty, so they can be filled in.
function read(row, raw) {
    var p = row.parts
    if (row.json) return fromJson(raw(p[0].key, p[0]["default"]))
    var cmds = list(raw(p[0].key, p[0]["default"])), names = list(raw(p[1].key, p[1]["default"])), out = []
    for (var i = 0; i < Math.max(cmds.length, names.length); i++)
        out.push([i < names.length ? String(names[i]) : "", i < cmds.length ? String(cmds[i]) : ""])
    return out
}
function list(v) {   // a JS array, or a list from Python (a sequence, not an Array)
    var out = []
    if (v && typeof v === "object" && typeof v.length === "number") for (var i = 0; i < v.length; i++) out.push(v[i])
    return out
}
function fromJson(text) {
    var a
    try { a = JSON.parse(String(text === undefined || text === null ? "[]" : text)) } catch (e) { return [] }
    if (!Array.isArray(a)) return []
    return a.filter(function(e) { return e !== null && typeof e === "object" })
            .map(function(e) { return [String(e.title === undefined ? "" : e.title), String(e.cmd === undefined ? "" : e.cmd)] })
}

// What to store for these entries: [[key, value], ...], written together.
function writes(row, entries) {
    var e = clean(entries), p = row.parts
    if (row.json) return [[p[0].key, JSON.stringify(e.map(function(x) { return { title: x[0], cmd: x[1] } }))]]
    return [[p[0].key, e.map(function(x) { return x[1] })], [p[1].key, e.map(function(x) { return x[0] })]]
}
// Names and commands trimmed, a command's runs of spaces made one (each space starts a new word),
// and rows with neither a name nor a command left out.
function clean(entries) {
    var out = []
    for (var i = 0; i < entries.length; i++) {
        var n = String(entries[i][0]).trim(), c = String(entries[i][1]).trim().replace(/ +/g, " ")
        if (n !== "" || c !== "") out.push([n, c])
    }
    return out
}
function same(a, b) { return JSON.stringify(clean(a || [])) === JSON.stringify(clean(b || [])) }

// What is wrong with one entry: "" (nothing), "blank" (left out when saved), "name", "command",
// "quotes" (Dash to Panel would pass the quote marks on as part of the words) or "expand" (~ or a
// $VARIABLE, which only a shell fills in: the program would get them as they are).
function problem(e) {
    var n = String(e[0]).trim(), c = String(e[1]).trim()
    if (n === "" && c === "") return "blank"
    if (n === "") return "name"
    if (c === "") return "command"
    if (c === TERMINAL) return ""
    if (/["'`\\]/.test(c)) return "quotes"
    if (/(^| )~/.test(c) || /\$[A-Za-z_{]/.test(c)) return "expand"
    return ""
}
// The program a command runs: its first word ("" for the default terminal).
function program(cmd) {
    var c = String(cmd).trim()
    return c === "" || c === TERMINAL ? "" : c.split(" ")[0]
}
