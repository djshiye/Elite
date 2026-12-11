pragma Singleton
import QtQuick
import Elite.Native

// The screens' one source of data and actions. Every field and action comes from the app's Python
// bridge (elite_app/bridge/store.py, registered as Elite.Native/EliteBridge): the modules and their
// settings, each setting's value, each module's state, the update report, the takeover note, the
// Arch login-glass reminder and what ids in lists stand for. The pure helpers below (search,
// wording, formatting) work on that data in QML, as the design prototype's Store did.
// Screens never assign to Store: they call its functions, which call the bridge.
QtObject {
    id: store

    // ---- from the bridge -----------------------------------------------------------------------
    readonly property int revision: EliteBridge.revision
    readonly property var modules: EliteBridge.modules
    readonly property var values: EliteBridge.values
    readonly property var statuses: EliteBridge.statuses
    readonly property string gnomeVersion: EliteBridge.gnomeVersion
    readonly property string distro: EliteBridge.distro
    readonly property bool firstRun: EliteBridge.firstRun
    readonly property var update: EliteBridge.update
    readonly property string updatePhase: EliteBridge.updatePhase
    readonly property string checkedAt: EliteBridge.checkedAt
    readonly property string updateError: EliteBridge.updateError
    readonly property var takeover: EliteBridge.takeover
    readonly property bool takeoverSeen: EliteBridge.takeoverSeen
    readonly property var putBack: EliteBridge.putBack
    readonly property var loginGlass: EliteBridge.loginGlass
    readonly property string loginGlassPhase: EliteBridge.loginGlassPhase
    readonly property var knownIconsRaw: EliteBridge.knownIconsRaw
    readonly property var otherExtensions: EliteBridge.otherExtensions
    readonly property var installedApps: EliteBridge.installedApps
    // The prototype drew stand-ins for app icons; the app draws the real theme icon (iconSource).
    readonly property var standIns: ({})

    // A sentence that finishes an action or reports a problem: App shows it in the toast.
    signal message(string text)
    property Connections _bridge: Connections {
        target: EliteBridge
        function onMessage(text) { store.message(text) }
    }
    function _said(err) { if (err) message(err); return err }

    // ---- actions ---------------------------------------------------------------------------------
    function setValue(mid, key, v) { return _said(EliteBridge.setValue(mid, key, v)) }
    function reset(mid, key) { return _said(EliteBridge.reset(mid, key)) }
    function resetModule(mid) { return EliteBridge.resetModule(mid) }
    function restore(mid, saved) { return _said(EliteBridge.restore(mid, saved)) }
    function variantText(mid, key) { return EliteBridge.variantText(mid, key) }
    function setVariantText(mid, key, text) { return EliteBridge.setVariantText(mid, key, text) }
    function setEnabled(mid, on) { return _said(EliteBridge.setEnabled(mid, on)) }
    function openSettings(mid) { return _said(EliteBridge.openSettings(mid)) }
    function checkUpdates() { EliteBridge.checkUpdates() }
    function installUpdate() { EliteBridge.installUpdate() }
    function dismissWelcome() { EliteBridge.dismissWelcome() }
    function markTakeoverSeen() { EliteBridge.markTakeoverSeen() }
    function putBackOwnCopy(mid) { return _said(EliteBridge.putBackOwnCopy(mid)) }
    function useEliteCopy(mid) { return _said(EliteBridge.useEliteCopy(mid)) }
    function openBackupFolder() { return _said(EliteBridge.openBackupFolder()) }
    function loginGlassTurnOn() { EliteBridge.loginGlassTurnOn() }
    function loginGlassDismiss() { return _said(EliteBridge.loginGlassDismiss()) }
    function loginGlassDone() { EliteBridge.loginGlassDone() }
    function openLink(url) { return _said(EliteBridge.openLink(url)) }
    function logOut() { EliteBridge.logOut() }
    function copyText(text) { EliteBridge.copyText(text) }
    function applyScenario(name) { }          // the prototype's review states; the app shows the real ones

    // A theme icon by name, drawn by the app's image provider. Names are checked here and there.
    function iconSource(name) {
        return typeof name === "string" && /^[A-Za-z0-9_.+-]+$/.test(name) ? "image://icon/" + name : ""
    }

    // ---- Tray Icons' known icons ------------------------------------------------------------------
    // One JSON object per icon Tray Icons has seen ({"key", "title", "iconName", "active"}), written
    // by the extension. Read as data, defensively, as Tray Icons' own preferences do.
    readonly property var knownIcons: {
        var out = [], seen = {}
        var raw = knownIconsRaw || []
        for (var i = 0; i < raw.length && out.length < 200; i++) {
            var o
            try { o = JSON.parse(raw[i]) } catch (e) { continue }
            if (!o || typeof o !== "object" || Array.isArray(o) || typeof o.key !== "string" || o.key === "" || seen[o.key]) continue
            seen[o.key] = true
            out.push({ key: o.key, title: typeof o.title === "string" && o.title !== "" ? o.title : o.key,
                       iconName: typeof o.iconName === "string" && /^[A-Za-z0-9_.+-]+$/.test(o.iconName) ? o.iconName : "",
                       active: o.active === true })
        }
        return out
    }
    // What a key in Tray Icons' lists is: its name, whether it is in the panel now, and the Elite
    // module it belongs to (other extensions' panel buttons are keyed "ext:<their uuid>").
    function knownIcon(key) {
        for (var i = 0; i < knownIcons.length; i++) {
            var e = knownIcons[i]
            if (e.key !== key) continue
            var m = key.indexOf("ext:") === 0 ? moduleByUuid(key.substring(4)) : null
            return { key: key, title: e.title, iconName: e.iconName, active: e.active, seen: true, module: m }
        }
        return { key: key, title: key, iconName: "", active: false, seen: false, module: null }
    }
    function moduleByUuid(uuid) {
        for (var i = 0; i < modules.length; i++) if (modules[i].uuid && modules[i].uuid === uuid) return modules[i]
        return null
    }

    // Lists whose values are ids (a setting's "items"): what each id stands for, as
    // {title, caption, module, art, icon, seen}. Ids the computer doesn't know show as they are, with the reason.
    function itemInfo(source, key) {
        var i
        if (source === "trayicons-known") {
            var k = knownIcon(key)
            return { title: k.title, module: k.module, seen: k.seen, art: null, icon: k.module ? "" : iconSource(k.iconName),
                     caption: !k.seen ? qsTr("Not seen on this computer yet")
                            : k.module ? qsTr("Elite module")
                            : k.active ? qsTr("Running") : qsTr("Not running") }
        }
        if (source === "extensions") {
            var m = moduleByUuid(key)
            if (m) return { title: m.name, module: m, seen: true, art: null, icon: "", caption: qsTr("Elite module") }
            for (i = 0; i < otherExtensions.length; i++)
                if (otherExtensions[i].uuid === key)
                    return { title: otherExtensions[i].name, module: null, seen: true, art: null,
                             icon: iconSource("application-x-addon"), caption: "" }
            return { title: key, module: null, seen: false, art: null, icon: "", caption: qsTr("Not installed on this computer") }
        }
        if (source === "apps") {
            for (i = 0; i < installedApps.length; i++)
                if (installedApps[i].id === key)
                    return { title: installedApps[i].name, module: null, seen: true, art: null,
                             icon: iconSource(installedApps[i].icon), caption: "" }
            return { title: key, module: null, seen: false, art: null, icon: "", caption: qsTr("Not installed on this computer") }
        }
        return { title: key, module: null, seen: true, art: null, icon: "", caption: "" }
    }
    // What can be added to such a list: the ids the computer knows that aren't in it yet.
    function itemChoices(source, exclude) {
        var all = [], i
        if (source === "trayicons-known") for (i = 0; i < knownIcons.length; i++) all.push(knownIcons[i].key)
        if (source === "extensions") {
            for (i = 0; i < modules.length; i++) if (modules[i].uuid) all.push(modules[i].uuid)
            for (i = 0; i < otherExtensions.length; i++) all.push(otherExtensions[i].uuid)
        }
        if (source === "apps") for (i = 0; i < installedApps.length; i++) all.push(installedApps[i].id)
        return all.filter(function(k) { return !exclude || exclude.indexOf(k) < 0 })
    }

    // ---- modules, rows, values ----------------------------------------------------------------------
    function module(id) {
        for (var i = 0; i < modules.length; i++) if (modules[i].id === id) return modules[i]
        return null
    }
    function rows(mid) {
        var m = module(mid), out = []
        if (!m) return out
        for (var s = 0; s < m.sections.length; s++)
            for (var r = 0; r < m.sections[s].rows.length; r++) out.push(m.sections[s].rows[r])
        return out
    }
    function row(mid, key) {
        var rs = rows(mid)
        for (var i = 0; i < rs.length; i++) if (rs[i].key === key) return rs[i]
        return null
    }
    function value(mid, key) {
        var v = values[mid] ? values[mid][key] : undefined
        if (v !== undefined) return v
        var r = row(mid, key)
        return r ? r["default"] : undefined
    }
    function same(a, b) {
        if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) < 1e-9
        return JSON.stringify(a) === JSON.stringify(b)
    }
    function isChanged(mid, key) {
        var r = row(mid, key)
        return r ? !same(value(mid, key), r["default"]) : false
    }
    function changedKeys(mid) {
        var out = [], rs = rows(mid)
        for (var i = 0; i < rs.length; i++) if (isChanged(mid, rs[i].key)) out.push(rs[i].key)
        return out
    }
    function totalChanged() {
        var n = 0
        for (var i = 0; i < modules.length; i++) n += changedKeys(modules[i].id).length
        return n
    }

    function status(mid) {
        var s = statuses[mid]
        return s ? s : { state: "unknown", on: false, detail: "" }
    }
    function needsYou() {
        var n = []
        for (var i = 0; i < modules.length; i++) {
            var st = status(modules[i].id).state
            if (st === "error" || st === "outdated" || st === "needs-relogin") n.push(modules[i].id)
        }
        return n
    }
    function offModules() {
        var n = []
        for (var i = 0; i < modules.length; i++) if (status(modules[i].id).state === "off") n.push(modules[i].id)
        return n
    }

    // ---- words ---------------------------------------------------------------------------------
    readonly property var numberWords: [qsTr("no"), qsTr("one"), qsTr("two"), qsTr("three"), qsTr("four"),
                                        qsTr("five"), qsTr("six"), qsTr("seven"), qsTr("eight"), qsTr("nine")]
    function count(n) { return n < numberWords.length ? numberWords[n] : String(n) }
    // qsTr("%n thing(s)", "", n) needs a .qm for its plural forms; v1 ships none (English only), so
    // English plurals are made here. Translations pass through.
    function plural(s, n) { return s.indexOf("(s)") < 0 ? s : s.replace(/\(s\)/g, n === 1 ? "" : "s") }
    function names(ids) {
        var n = []
        for (var i = 0; i < ids.length; i++) { var m = module(ids[i]); n.push(m ? m.name : ids[i]) }
        if (n.length <= 1) return n.join("")
        return qsTr("%1 and %2").arg(n.slice(0, -1).join(", ")).arg(n[n.length - 1])
    }
    function versionText(m) {
        if (!m || !m.version) return ""
        return m.version.indexOf("Snapshot") === 0 ? m.version : qsTr("Version %1").arg(m.version)
    }
    function fmt(spec, x) {
        if (x === undefined || x === null) return ""
        if (spec.special && spec.kind === "int" && spec.special[String(Math.round(x))] !== undefined)
            return spec.special[String(Math.round(x))]     // "Default", "Never", "None"
        if (spec.percent) return Math.round(Number(x) * 100) + "%"
        var u = spec.unit ? (spec.unit === "%" || spec.unit === "/s" ? spec.unit : " " + spec.unit) : ""
        if (spec.kind === "double") {
            var span = (spec.max - spec.min)
            var d = span <= 2 ? 2 : (span <= 20 ? 1 : 0)
            return Number(x).toFixed(d) + u
        }
        if (spec.kind === "int") return Math.round(x) + u
        return String(x)
    }
    // "<Super><Shift>v" as the keys a person presses: ["Super", "Shift", "V"].
    function accelKeys(a) {
        var names = { "super": "Super", "primary": "Ctrl", "control": "Ctrl", "ctrl": "Ctrl", "shift": "Shift",
                      "alt": "Alt", "meta": "Super", "hyper": "Hyper" }
        var keys = [], m, re = /<([^>]+)>/g
        while ((m = re.exec(a)) !== null) keys.push(names[m[1].toLowerCase()] || m[1])
        var rest = String(a).replace(/<[^>]+>/g, "")
        var named = { "space": "Space", "return": "Enter", "tab": "Tab", "escape": "Esc", "backspace": "Backspace",
                      "delete": "Delete", "insert": "Insert", "home": "Home", "end": "End", "page_up": "Page Up",
                      "page_down": "Page Down", "period": ".", "comma": ",", "slash": "/", "grave": "`" }
        if (rest) keys.push(named[rest.toLowerCase()] || (rest.length === 1 ? rest.toUpperCase() : rest))
        return keys
    }
    function accelText(a) { return accelKeys(a).join("+") }
    // A value in words: "On", "Bottom", "40%", "3 items".
    function describe(spec, x) {
        if (spec.kind === "bool") return x ? qsTr("On") : qsTr("Off")
        if (spec.kind === "choice") {
            for (var i = 0; i < spec.choices.length; i++) if (spec.choices[i][0] === x) return spec.choices[i][1]
            return String(x)
        }
        if (spec.kind === "strv" && spec.shortcut) return x && x.length ? x.map(accelText).join(", ") : qsTr("None")
        if (spec.kind === "strv") return x && x.length ? plural(qsTr("%n item(s)", "", x.length), x.length) : qsTr("None")
        if (spec.kind === "color") return String(x).toUpperCase()
        if (spec.kind === "string") return x === "" ? qsTr("Empty") : String(x)
        return fmt(spec, x)
    }
    // Every changed setting, for the Overview's list: [{mid, key, spec}], in sidebar order.
    function allChanges() {
        var out = []
        for (var i = 0; i < modules.length; i++) {
            var keys = changedKeys(modules[i].id)
            for (var k = 0; k < keys.length; k++)
                out.push({ mid: modules[i].id, key: keys[k], spec: row(modules[i].id, keys[k]) })
        }
        return out
    }
    // Settings whose name, description or module name contain every word of the query.
    function search(q) {
        var words = q.toLowerCase().split(/\s+/).filter(function(w) { return w.length > 0 })
        var out = []
        if (!words.length) return out
        for (var i = 0; i < modules.length; i++) {
            var m = modules[i], hits = []
            for (var s = 0; s < m.sections.length; s++) {
                var sec = m.sections[s]
                for (var r = 0; r < sec.rows.length; r++) {
                    var row = sec.rows[r]
                    var hay = (row.title + " " + (row.subtitle || "") + " " + m.name + " " + sec.title).toLowerCase()
                    var ok = true
                    for (var w = 0; w < words.length; w++) if (hay.indexOf(words[w]) < 0) { ok = false; break }
                    if (ok) hits.push({ section: sec.title, spec: row })
                }
            }
            if (hits.length) out.push({ module: m, hits: hits })
        }
        return out
    }

    function takeoverRows() {
        var out = []
        for (var i = 0; i < takeover.length; i++) {
            var m = module(takeover[i][0])
            out.push({ id: takeover[i][0], name: m ? m.name : takeover[i][0], yours: takeover[i][1],
                       elite: m ? m.version : "", back: !!putBack[takeover[i][0]] })
        }
        return out
    }
}
