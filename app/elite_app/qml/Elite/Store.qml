pragma Singleton
import QtQuick
import Elite.Native
import "gvariant.js" as GV
import "css.js" as Css
import "spawnitems.js" as SI
import "menus.js" as Menus

// The screens' one source of data and actions: the app's side of the design's Store.
// Every field and action comes from the app's Python bridge (elite_app/bridge/store.py, registered
// as Elite.Native/EliteBridge): the modules and their settings, each setting's value, each module's
// state, the update report, the takeover note, the Arch login-glass reminder, what ids in lists
// stand for and whether the icon theme has an icon. The helpers below (search, wording, structured
// values in words) work on that data in QML, as the design's Store does, and the state screens
// share (sheets open, the setting being pointed at) lives here too.
// Screens never assign to Store: they call its functions, which call the bridge. An action that
// can fail returns "" or a sentence, and says the sentence once, through `message`.
QtObject {
    id: store

    // ---- from the bridge -----------------------------------------------------------------------
    readonly property int revision: EliteBridge.revision
    // Each of Everbar's right-click menus is one setting of kind "menu", in the place of its keys
    // (menus.js), as the design's Store shapes them.
    readonly property var modules: (EliteBridge.modules || []).map(function(m) { return Menus.shapeModule(m) })
    readonly property var values: EliteBridge.values
    readonly property var statuses: EliteBridge.statuses
    readonly property string gnomeVersion: EliteBridge.gnomeVersion
    readonly property string distro: EliteBridge.distro
    readonly property string appVersion: EliteBridge.appVersion
    readonly property string releasesUrl: EliteBridge.releasesUrl     // the bridge opens it; QML never fetches it
    // About Elite: its two links (the bridge opens only these and the modules' pages) and its licence.
    readonly property string websiteUrl: EliteBridge.websiteUrl
    readonly property string issuesUrl: EliteBridge.issuesUrl
    readonly property string licenceName: EliteBridge.licenceName
    readonly property string licenceText: EliteBridge.licenceText
    readonly property bool firstRun: EliteBridge.firstRun
    readonly property var update: EliteBridge.update
    readonly property string updatePhase: EliteBridge.updatePhase
    readonly property string checkedAt: EliteBridge.checkedAt
    readonly property string updateError: EliteBridge.updateError
    readonly property bool updatesAvailable: EliteBridge.updatesAvailable   // the core can check and install
    readonly property var takeover: EliteBridge.takeover
    readonly property var takeoverEntries: EliteBridge.takeoverEntries
    readonly property var takeoverBusy: EliteBridge.takeoverBusy      // modules whose copy is being swapped now
    readonly property bool takeoverSeen: EliteBridge.takeoverSeen
    readonly property bool takeoverSaved: takeoverEntries.some(function(e) { return e.canRestore || e.back })     // one can still come back
    readonly property bool takeoverAllSaved: takeoverEntries.every(function(e) { return e.canRestore || e.back })
    readonly property string takeoverInto: EliteBridge.takeoverInto      // the one module that does the work of them all, or ""
    readonly property var putBack: EliteBridge.putBack
    readonly property string backupFolder: EliteBridge.backupFolder
    readonly property var loginGlass: EliteBridge.loginGlass
    readonly property string loginGlassPhase: EliteBridge.loginGlassPhase
    readonly property string loginGlassNote: EliteBridge.loginGlassNote       // why it didn't work, what to do
    readonly property bool loginGlassWarn: EliteBridge.loginGlassWarn
    readonly property string loginGlassMessage: EliteBridge.loginGlassMessage
    readonly property var knownIconsRaw: EliteBridge.knownIconsRaw
    readonly property var otherExtensions: EliteBridge.otherExtensions
    readonly property var installedApps: EliteBridge.installedApps
    // A setup file that was picked and checked, waiting for Load (what it changes), or null.
    readonly property var setupPending: EliteBridge.setupPending
    // Check and repair: what is broken ({key, title, detail, action, module_id, command} each), and how
    // looking or fixing goes ("checking", "fixing", "done" or "").
    readonly property var findings: EliteBridge.findings
    readonly property bool repairAvailable: EliteBridge.repairAvailable
    readonly property string repairPhase: EliteBridge.repairPhase
    readonly property string repairStep: EliteBridge.repairStep
    readonly property var repairResults: EliteBridge.repairResults
    readonly property bool repairRelogin: EliteBridge.repairRelogin
    readonly property string repairError: EliteBridge.repairError
    readonly property var restorePoints: EliteBridge.restorePoints
    // The same setup on every computer, through a folder you already sync: all that the sheet and the Overview show of
    // it (bridge/samewords.py). followers: the computers that change with this one ("laptop and tv"), or "".
    readonly property var sameSetup: EliteBridge.same
    readonly property string followers: sameSetup.mode === "on" ? sameSetup.names : ""
    readonly property var news: EliteBridge.news          // release notes by module id, once asked for
    // Undoing a module's update (bridge/undoing.py): what can be undone by module id, how the one change goes ("",
    // working, done, failed), and what came of it: {id, newest, title, text, detail, again, login, note}.
    readonly property var undos: EliteBridge.undo
    readonly property string undoPhase: EliteBridge.undoPhase
    readonly property var undoResult: EliteBridge.undoResult
    // The design draws made-up tiles for a few apps in its renders; the app draws the theme's own
    // icon, or a plain tile when the theme has none.
    readonly property var standIns: ({})

    // ---- said in words ---------------------------------------------------------------------------
    // A finished action, for the toast and the screen reader ("Saved …", "Reset …"), with a function that
    // undoes it (it returns why it couldn't, or ""), or null. A JavaScript function, so this stays on the QML side.
    signal note(string text, var undo)
    // A sentence from the bridge: the result of an action, or (warning) a problem from outside. App shows it.
    signal message(string text, bool warning)
    // A change that was refused or failed: the toast shows it with a warning sign, not a check mark.
    signal problem(string text)
    property Connections _bridge: Connections {
        target: EliteBridge
        function onMessage(text) { store.message(text, false) }
        function onProblem(text) { store.message(text, true) }
        function onSameArrived(text, undo) { store.note(text, undo ? function() { store.sameUndo() } : null) }
        function onSameStarted(text, undo) { store.note(text, undo ? function() { store.sameUndoStart() } : null) }
    }
    function _said(err) { if (err) problem(err); return err || "" }

    // ---- what screens share ----------------------------------------------------------------------
    // Sheets open now: the window dims under them and GNOME's shortcuts wait.
    property int sheets: 0
    function sheetOpened() { sheets++ }
    function sheetClosed() { sheets = Math.max(0, sheets - 1) }
    // The setting being pointed at or focused, "<module>:<key>": previews show what it does only then.
    property string pointedSetting: ""
    function setPointed(key) { pointedSetting = key }
    function clearPointed(key) { if (pointedSetting === key) pointedSetting = "" }

    // ---- actions -----------------------------------------------------------------------------------
    function setValue(mid, key, v) {
        var r = menuRow(mid, key)
        return r ? setMenu(mid, r, v) : _saidFor(mid, key, EliteBridge.setValue(mid, key, v))
    }
    function reset(mid, key) {
        var r = menuRow(mid, key)
        if (r) return _saidFor(mid, key, EliteBridge.resetMany(mid, r.parts.map(function(p) { return p.key })))
        return _saidFor(mid, key, EliteBridge.reset(mid, key))
    }
    // A setting that couldn't change: the toast names it ("Frost: That value is out of range."); the
    // caller gets the bare sentence, for a message beside the control.
    function _saidFor(mid, key, err) {
        if (err) { var r = row(mid, key); problem(r && r.title ? qsTr("%1: %2").arg(r.title).arg(err) : err) }
        return err || ""
    }
    // A menu's entries, [[name, command], ...]: its keys are written in one change (a pair's two lists
    // never disagree; Everbar hides the entries while they do).
    function setMenu(mid, r, entries) { return _saidFor(mid, r.key, EliteBridge.setMany(mid, Menus.writes(r, entries))) }
    function menuSummary(entries) {
        var names = Menus.clean(entries || []).map(function(e) { return e[0] || qsTr("Unnamed") })
        return names.length ? joinNames(names, 2) : qsTr("None")      // two names fit beside the Edit button
    }
    // Whether a command's program is installed: the bridge looks it up on the PATH as Everbar
    // does (GLib.find_program_in_path). Nothing is run.
    function hasProgram(word) { return EliteBridge.hasProgram(String(word)) }
    function resetModule(mid) { return EliteBridge.resetModule(mid) }        // {saved: what they were, for Undo; error}
    function restore(mid, saved) { return _said(EliteBridge.restore(mid, saved)) }
    // A structured value as GLib text (`gsettings get` style), and back. The bridge checks the text
    // with GLib's own parser against the setting's type.
    function variantText(mid, key) { return EliteBridge.variantText(mid, key) }
    function setVariantText(mid, key, text) { return _said(EliteBridge.setVariantText(mid, key, text)) }
    function setEnabled(mid, on) { return _said(EliteBridge.setEnabled(mid, on)) }
    function keepOld(mid) { return _said(EliteBridge.keepOld(mid)) }        // the extensions a module could take over from stay
    function openSettings(mid) { return _said(EliteBridge.openSettings(mid)) }
    function installModule(mid) { return _said(EliteBridge.installModule(mid)) }   // GNOME asks first; the outcome comes as a toast
    function openLink(url) { return _said(EliteBridge.openLink(url)) }    // only Elite's own project pages
    function checkUpdates() { EliteBridge.checkUpdates(); return "" }
    function checkIfStale() { EliteBridge.checkIfStale(); return "" }     // Updates opened: an old check is made again
    function installUpdate() { EliteBridge.installUpdate(); return "" }
    function dismissWelcome() { EliteBridge.dismissWelcome(); return "" }
    function markTakeoverSeen() { EliteBridge.markTakeoverSeen(); return "" }
    function putBackOwnCopy(mid) { return _said(EliteBridge.putBackOwnCopy(mid)) }
    function useEliteCopy(mid) { return _said(EliteBridge.useEliteCopy(mid)) }
    function openBackupFolder() { return _said(EliteBridge.openBackupFolder()) }
    function loginGlassTurnOn() { EliteBridge.loginGlassTurnOn(); return "" }
    function loginGlassDismiss() { return _said(EliteBridge.loginGlassDismiss()) }
    function loginGlassDone() { EliteBridge.loginGlassDone(); return "" }
    // Your setup in a file: save it (GNOME's file chooser asks where), pick one to load (the sheet
    // then says what it changes), load it (Undo puts everything back), or put the picked one away.
    function saveSetup() { EliteBridge.saveSetup(); return "" }
    function chooseSetup() { EliteBridge.chooseSetup(); return "" }
    function cancelSetup() { EliteBridge.cancelSetup(); return "" }
    function loadSetup() { return _said(EliteBridge.loadSetup()) }
    function undoLoadSetup() { return _said(EliteBridge.undoLoadSetup()) }
    function loadCanBeUndone() { return EliteBridge.loadCanBeUndone() }
    function checkHealth() { EliteBridge.checkHealth(); return "" }
    function repairAll() { EliteBridge.repairAll(); return "" }
    function closeRepair() { EliteBridge.closeRepair(); return "" }
    function copyRepairReport() { EliteBridge.copyRepairReport(); return "" }
    function refreshRestorePoints() { EliteBridge.refreshRestorePoints(); return "" }
    function saveRestorePoint() { return _said(EliteBridge.saveRestorePoint()) }
    function useRestorePoint(name) { return _said(EliteBridge.useRestorePoint(name)) }   // the setup sheet then says what changes
    // The same setup on every computer. Each of these answers through `sameSetup`.
    function sameSuggest() { EliteBridge.sameSuggest() }                    // folders to offer, or the newest state
    function samePick() { EliteBridge.samePick() }                          // GNOME's file chooser asks for the folder
    function sameUse(path) { EliteBridge.sameUse(path) }                    // one that was offered
    function sameStart(keep) { EliteBridge.sameStart(keep) }                // "theirs" or "mine": whose setup they share
    function sameCancel() { EliteBridge.sameCancel() }
    function sameUndoStart() { EliteBridge.sameUndoStart() }
    function sameAnswer(ask, yes) { EliteBridge.sameAnswer(ask, yes) }      // changes with commands in them
    function sameUndo() { EliteBridge.sameUndo() }                          // the last change that came in
    function sameModule(mid, same) { EliteBridge.sameModule(mid, same) }
    function sameForget(id) { EliteBridge.sameForget(id) }
    function sameStop() { EliteBridge.sameStop() }
    // What a setup does to one module, in words: what it sets, what goes back to Elite's defaults, on or off.
    function changeLines(m) {
        var out = []
        if (m.set.length) out.push(qsTr("Sets %1").arg(joinNames(m.set, 3)))
        if (m.reset.length) out.push(plural(qsTr("Puts %1 back to Elite’s default(s)", "", m.reset.length), m.reset.length)
                                     .replace("%1", joinNames(m.reset, 3)))
        if (m.turn === "on") out.push(qsTr("Turns on"))
        else if (m.turn === "off") out.push(qsTr("Turns off"))
        return out
    }
    function fetchNews(ids) { EliteBridge.fetchNews(ids); return "" }
    // now and target: the installed version and the one to go back to, as the question named them. Then the system asks
    // for the password.
    function undoUpdate(id, newest, now, target) { EliteBridge.undoUpdate(id, newest, now, target) }
    function seeUndo(seen) { EliteBridge.seeUndo(seen) }                     // its sheet opened, or closed
    function logOut() { EliteBridge.logOut() }                              // GNOME's own dialog asks first
    function copyText(text) { EliteBridge.copyText(String(text)) }
    function preparePages() { return EliteBridge.preparePages() }
    function giveBackMemory() { EliteBridge.giveBackMemory() }            // while idle: freed memory back to the system         // before a page is made or shown: true with a screen reader on

    // A theme icon by name, drawn by the app's image provider (names only, never a path), or "" when
    // the icon theme doesn't have it, so the screen draws its stand-in. The URL carries the icon
    // theme's revision, so every icon is asked for again when the person changes their icon theme.
    function iconSource(name) {
        var rev = EliteBridge.iconRevision
        return typeof name === "string" && EliteBridge.hasIcon(name) ? "image://icon/" + name + "?v=" + rev : ""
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
                       iconName: typeof o.iconName === "string" && /^[A-Za-z0-9_.+-]{1,128}$/.test(o.iconName) ? o.iconName : "",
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
    // {title, caption, module, art: [colour, glyph] or null, iconName, seen}. Screens draw iconName
    // through iconSource (AppIcon). Ids the computer doesn't know show as they are, with the reason.
    function itemInfo(source, key) {
        var i
        if (source === "trayicons-known") {
            var k = knownIcon(key)
            return { title: k.title, module: k.module, seen: k.seen, art: null,
                     iconName: k.module ? "" : k.iconName,
                     caption: !k.seen ? qsTr("Not seen on this computer yet")
                            : k.module ? qsTr("Elite module")
                            : k.active ? qsTr("Running") : qsTr("Not running") }
        }
        if (source === "extensions") {
            var m = moduleByUuid(key)
            if (m) return { title: m.name, module: m, seen: true, art: null, caption: qsTr("Elite module") }
            for (i = 0; i < otherExtensions.length; i++)
                if (otherExtensions[i].uuid === key)
                    return { title: otherExtensions[i].name, module: null, seen: true, art: ["#6f7785", "puzzle"], caption: "" }
            return { title: key, module: null, seen: false, art: null, caption: qsTr("Not installed on this computer") }
        }
        if (source === "apps") {
            for (i = 0; i < installedApps.length; i++)
                if (installedApps[i].id === key)
                    return { title: installedApps[i].name, module: null, seen: true, art: null,
                             iconName: installedApps[i].icon, caption: "" }
            return { title: appWords(key), module: null, seen: false, art: null,
                     caption: qsTr("Not installed on this computer") + " · " + key.replace(/\.desktop$/, "") }
        }
        return { title: key, module: null, seen: true, art: null, caption: "" }
    }
    // An app that isn't installed has no name here, only its id: "com.mattjakeman.ExtensionManager.desktop"
    // reads as "Extension Manager", and one whose last word says little takes the word before it too:
    // "com.spotify.Client" as "Spotify Client".
    function appWords(id) {
        var parts = String(id).replace(/\.desktop$/, "").split("."), last = parts.pop()
        if (/^(app|application|browser|client|desktop|gui|launcher|main|player|ui)$/i.test(last) && parts.length > 1)
            last = parts.pop() + " " + last
        return last.replace(/([a-z\d]{2})([A-Z][a-z])/g, "$1 $2").split(/[-_ ]+/).filter(Boolean).map(function(w) {
            return /[A-Z]/.test(w) ? w : w.charAt(0).toUpperCase() + w.slice(1)
        }).join(" ") || String(id)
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
    // Each module's rows in order, and by key: made once each time the modules change, so a lookup
    // is not a walk over every row (changedKeys asks once per row: Everbar has 290).
    readonly property var rowIndex: {
        var out = {}
        for (var i = 0; i < modules.length; i++) {
            var m = modules[i], list = [], byKey = {}
            for (var s = 0; m.sections && s < m.sections.length; s++)
                for (var r = 0; r < m.sections[s].rows.length; r++) {
                    var x = m.sections[s].rows[r]
                    list.push(x)
                    byKey[x.key] = x
                }
            out[m.id] = { list: list, byKey: byKey }
        }
        return out
    }
    function rows(mid) {
        var ix = rowIndex[mid]
        return ix ? ix.list.slice() : []
    }
    function row(mid, key) {
        var ix = rowIndex[mid]
        return ix && ix.byKey.hasOwnProperty(key) ? ix.byKey[key] : null
    }
    function menuRow(mid, key) {
        var r = row(mid, key)
        return r && r.kind === "menu" ? r : null
    }
    function value(mid, key) {
        var r = menuRow(mid, key)
        if (r) return Menus.read(r, function(k, d) { return stored(mid, k, d) })
        var v = values[mid] ? values[mid][key] : undefined
        if (v !== undefined) return v
        r = row(mid, key)
        return r ? r["default"] : undefined
    }
    function stored(mid, key, dflt) {        // one GSettings key as stored (a menu's parts)
        var v = values[mid] ? values[mid][key] : undefined
        return v !== undefined ? v : dflt
    }
    function same(a, b) {
        if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) < 1e-9
        return JSON.stringify(a) === JSON.stringify(b)
    }
    function isChanged(mid, key) {
        var r = row(mid, key)
        if (!r) return false
        return r.kind === "variant" ? !sameVariant(r, value(mid, key), r["default"]) : !same(value(mid, key), r["default"])
    }
    // Structured values come as plain JSON (GLib text for a type with no plain form). Compared as GLib
    // prints them, dict entries in any order, so 1 and 1.0 in an a{sd} are the same value.
    function sameVariant(spec, a, b) {
        if (a === b) return true
        return GV.same(spec.type, GV.fromStore(spec.type, a), GV.fromStore(spec.type, b))
    }
    function changedKeys(mid) {
        var ix = rowIndex[mid], out = [], rs = ix ? ix.list : []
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
    // What is wrong with a module: its state, or that Elite can't read its settings. "" when nothing is.
    function wrong(mid) {
        var st = status(mid).state, m = module(mid)
        if (st === "error" || st === "outdated" || st === "needs-relogin" || st === "not-installed" || st === "unknown") return st
        return m && m.available === false ? "unreadable" : ""
    }
    readonly property bool checking: modules.some(function(m) { return status(m.id).state === "checking" })     // a slow start
    function needsYou() { return modules.map(function(m) { return m.id }).filter(function(id) { return wrong(id) !== "" }) }
    // The same, gathered by what is wrong and what helps, so that ten modules with one cause are one thing to read:
    // [{ cause, ids }], the worst first. One that can go back to the version before its update has that way out alone.
    readonly property var causes: ["error", "missing", "unreadable", "outdated", "waits-for-author", "unknown", "install", "needs-relogin"]
    function gathered(mids) {
        var out = []
        for (var i = 0; i < mids.length; i++) {
            var id = mids[i], c = wrong(id), st = status(id)
            if (c === "") continue
            if (c === "not-installed") c = st.canInstall || st.installing ? "install" : "missing"
            else if (c === "outdated" && module(id).origin === "third-party") c = "waits-for-author"
            var alone = (st.state === "error" || st.state === "outdated") && undoOf(id).recent === true
            var g = alone ? null : out.find(function(g) { return g.cause === c && !g.alone })
            if (g) g.ids.push(id)
            else out.push({ cause: c, ids: [id], alone: alone, place: causes.indexOf(c) * 100 + i })
        }
        return out.sort(function(a, b) { return a.place - b.place })
    }
    // Up to three by name, more by their number: "Spawn and Tray Icons", "ten modules".
    function namesOrCount(ids) { return ids.length <= 3 ? names(ids) : qsTr("%1 modules").arg(count(ids.length)) }
    // What Elite can fix itself. The Overview gathers it into one card when there is more than one thing,
    // or when it is something no module's own card says (a clash, a stopped service).
    function fixes() { return findings.filter(function(f) { return f.action === "fix" }) }
    function gatherFixes() {
        var f = fixes(), own = needsYou()
        return f.length > 1 || (f.length === 1 && !(f[0].code === "not-installed" && own.indexOf(f[0].module_id) >= 0))
    }
    function offModules() {
        var n = []
        for (var i = 0; i < modules.length; i++) if (status(modules[i].id).state === "off") n.push(modules[i].id)
        return n
    }

    // ---- structured settings, in words --------------------------------------------------------------
    function joinNames(names, max) {
        max = max || 3
        if (names.length === 0) return qsTr("Empty")
        if (names.length === 1) return names[0]
        if (names.length <= max) return qsTr("%1 and %2").arg(names.slice(0, -1).join(", ")).arg(names[names.length - 1])
        return qsTr("%1 and %2 more").arg(names.slice(0, max).join(", ")).arg(names.length - max)
    }
    function numText(x) { return Math.abs(x - Math.round(x)) < 1e-9 ? String(Math.round(x)) : String(Math.round(x * 1000) / 1000) }
    function structuredSummary(spec, x) {
        if (spec.kind === "menu") return menuSummary(x)
        var t = spec.type, v = GV.fromStore(t, x), f = SI.FIELDS[spec.key] || {}
        if (v === null) return typeof x === "string" ? x : JSON.stringify(x)
        if (/^a\{s[ynqiuxtd]\}$/.test(t)) {
            if (f.empty !== undefined && v.every(function(p) { return p[1] === f.empty })) return qsTr("Automatic")
            var unit = f.unit ? (f.unit === "°" || f.unit === "×" ? f.unit : " " + f.unit) : ""
            return v.map(function(p) {
                return SI.keyName(p[0]) + " " + (f.empty !== undefined && p[1] === f.empty ? qsTr("automatic") : numText(p[1]) + unit)
            }).join(" · ")
        }
        if (t === "(bi)") return v[0] ? v[1] + " px" : qsTr("From the theme")
        if (t === "(bs)") return v[0] ? Css.words(v[1]) : qsTr("From the theme")
        if (t === "aa{ss}") {
            var names = v.filter(function(p) { return GV.get(p, "id") !== "Spawn_Separator" })
                         .map(function(p) { return spawnEntry(p).title })
            return joinNames(names)
        }
        if (t === "a(ib)") {
            var shown = v.filter(function(p) { return p[1] }).map(function(p) { return SI.toggleName(spec.key, p[0]) })
            if (shown.length === 0) return qsTr("None shown")
            return shown.length <= 4 ? joinNames(shown, 4) : qsTr("%1 of %2 shown").arg(shown.length).arg(v.length)
        }
        if (t === "aas" && spec.key === "menu-themes") return joinNames(v.map(function(p) { return p[0] }), 2)
        return GV.print(t, v)
    }
    // One entry of Spawn's shortcut lists, menus and pinned apps: its name, what it is, its icon.
    function spawnEntry(pairs) {
        var d = {}
        for (var i = 0; i < pairs.length; i++) d[pairs[i][0]] = pairs[i][1]
        var id = d.id || ""
        if (d.isFolder === "true")
            return { title: d.name || qsTr("Folder"), caption: qsTr("Folder of apps"), art: ["#7d8794", "folder-open"], module: null, seen: true }
        if (id === "Spawn_PanelExtensionSettings" && status("everbar").state === "on")
            return { title: qsTr("Everbar settings"), caption: qsTr("The panel you use"), art: ["#6f7785", "sliders-horizontal"], module: null, seen: true }
        var b = SI.BUILTIN[id]
        if (b) return { title: b[0], module: null, seen: true, art: ["#6f7785", b[1]],
                        caption: id === "Spawn_Separator" ? qsTr("A line between items") : id === "Spawn_Spacer" ? qsTr("An empty space") : qsTr("Built into Spawn") }
        if (/^[a-z]+:\/\//.test(id) || id.charAt(0) === "/") {
            var leaf = decodeURIComponent(id.replace(/\/+$/, "").split("/").pop() || id)
            return { title: d.name || leaf, caption: id, art: ["#4a86c8", "folder-open"], module: null, seen: true }
        }
        var a = itemInfo("apps", id)
        if (!a.seen && d.name) a = Object.assign({}, a, { title: d.name })
        return a
    }
    // What can be added to one of those lists: Spawn's own entries that fit it, then apps.
    function spawnEntryChoices(key, work) {
        var ids = work.map(function(p) { return GV.get(p, "id") }), out = [], letter = SI.LIST_OF[key]
        if (letter) for (var id in SI.BUILTIN) {
            if (SI.BUILTIN[id][2].indexOf(letter) < 0) continue
            var many = id === "Spawn_Separator" || id === "Spawn_Spacer"
            if (!many && ids.indexOf(id) >= 0) continue
            out.push(JSON.stringify(id === "Spawn_Separator" ? [["id", id], ["name", "Separator"], ["icon", "list-remove-symbolic"]] : [["id", id]]))
        }
        if (key !== "directory-shortcuts")
            for (var i = 0; i < installedApps.length; i++)
                if (ids.indexOf(installedApps[i].id) < 0) out.push(JSON.stringify([["id", installedApps[i].id]]))
        return out
    }
    // One of Spawn's colour presets: its name, a sample of its text on its background, its colours.
    function presetInfo(p) {
        return { title: p[0], module: null, seen: true,
                 caption: qsTr("Text %1 pt · corners %2 px · border %3 px").arg(p[6]).arg(p[5]).arg(p[4]),
                 art: [Css.qt(p[1]), "type"], glyphColor: Css.qt(p[2]),
                 swatches: [Css.qt(p[8]), Css.qt(p[9]), Css.qt(p[10]), Css.qt(p[3])] }
    }

    // ---- words -------------------------------------------------------------------------------------
    readonly property var numberWords: [qsTr("no"), qsTr("one"), qsTr("two"), qsTr("three"), qsTr("four"),
                                        qsTr("five"), qsTr("six"), qsTr("seven"), qsTr("eight"), qsTr("nine"), qsTr("ten")]
    function count(n) { return n < numberWords.length ? numberWords[n] : String(n) }
    function capitalized(s) { return s.length ? s.charAt(0).toUpperCase() + s.slice(1) : s }
    // qsTr("%n thing(s)", "", n) needs a .qm for its plural forms; v1 ships none (English only), so
    // English plurals are made here. Translations pass through.
    function plural(s, n) { return s.indexOf("(s)") < 0 ? s : s.replace(/\(s\)/g, n === 1 ? "" : "s") }
    function names(ids) {
        var n = []
        for (var i = 0; i < ids.length; i++) { var m = module(ids[i]); n.push(m ? m.name : ids[i]) }
        if (n.length <= 1) return n.join("")
        return qsTr("%1 and %2").arg(n.slice(0, -1).join(", ")).arg(n[n.length - 1])
    }
    // The version installed now, as GNOME reports it (each module updates by itself), else the one Elite knows.
    function installedVersion(m) {
        if (!m) return ""
        var s = statuses[m.id]
        // Installed: its own release number, or none (an extensions.gnome.org upload counter isn't one).
        return (s && s.installed) ? String(s.version || "") : (m.version || "")
    }
    function versionText(m) {
        var v = installedVersion(m)
        if (!v) return ""
        return v.indexOf("Snapshot") === 0 ? v : qsTr("Version %1").arg(v)
    }
    // What can be undone for a module, {} for nothing. Not every version has a number people know: then it goes by words.
    function undoOf(id) { return undos[id] || ({}) }
    // Whether this module is being changed now, back or (newest) to the newer one again.
    function undoing(id, newest) { return undoPhase === "working" && undoResult.id === id && undoResult.newest === newest }
    function goBackText(id) {
        var u = undoOf(id)
        return undoing(id, false) ? qsTr("Going back…")
             : u.backTo ? qsTr("Go back to %1…").arg(u.backTo) : qsTr("Go back a version…")
    }
    function useNewestText(id) {
        var u = undoOf(id)
        return undoing(id, true) ? qsTr("Installing…")
             : u.newer ? qsTr("Use %1…").arg(u.newer)
             : u.skips ? qsTr("Use %1 again…").arg(u.skips) : qsTr("Use the newer version again…")
    }
    // The installed version isn't the one that runs: the next login starts it.
    function waitsForLogin(id) { var s = status(id); return s.waits === true || s.on && undoOf(id).waits === true || s.state === "needs-relogin" }
    function startsText(id) {
        var v = versionText(module(id))
        return v ? qsTr("%1 starts when you log in.").arg(v) : qsTr("It starts when you log in.")
    }
    // On Arch, packages only change together with the rest of the system.
    function byItself(id) { return distro !== "arch" || !undoOf(id).password }
    function nextText(id) { return byItself(id) ? qsTr("The next version comes by itself.") : qsTr("The next version comes with your system updates.") }
    function skippingText(id) {
        var u = undoOf(id), from = u.skips ? qsTr("You went back from %1.").arg(u.skips) : qsTr("You went back a version.")
        return from + " " + (waitsForLogin(id) ? startsText(id) : u.newer ? qsTr("Version %1 is out now.").arg(u.newer) : nextText(id))
    }
    // A module that fails, or doesn't support the GNOME that runs, since it was updated.
    function brokenText(id) {
        var u = undoOf(id)
        return u.from ? qsTr("It runs into an error. It was updated from %1 %2, so going back may help. GNOME also starts it again when you log in.").arg(u.from).arg(u.when)
                      : qsTr("It runs into an error. It was updated %1, so going back may help. GNOME also starts it again when you log in.").arg(u.when)
    }
    function outdatedText(id) {
        var u = undoOf(id), m = module(id)
        if (!u.recent) return qsTr("This version doesn’t support GNOME %1 yet.").arg(gnomeVersion) + " "
                              + (m.origin === "third-party" ? qsTr("Its author has to release one that does. GNOME then installs it by itself.")
                                                            : qsTr("The next %1 update brings one that does.").arg(m.name))
        var it = u.installed ? qsTr("Version %1").arg(u.installed) : qsTr("This version")
        return (u.from ? qsTr("%1 doesn’t support GNOME %2 yet. It was updated from %3 %4: go back to that one, or wait for the next update.").arg(it).arg(gnomeVersion).arg(u.from).arg(u.when)
                       : qsTr("%1 doesn’t support GNOME %2 yet. It was updated %3: go back to the version before, or wait for the next update.").arg(it).arg(gnomeVersion).arg(u.when))
    }
    // A numeric control's name with its unit in words, as a screen reader should say it:
    // "Icon size, in pixels". The value itself is read as a bare number.
    readonly property var unitNames: ({ "px": qsTr("in pixels"), "ms": qsTr("in milliseconds"), "%": qsTr("in percent"),
        "s": qsTr("in seconds"), "pt": qsTr("in points"), "°": qsTr("in degrees"), "×": qsTr("times the icon size"),
        "items": qsTr("in items"), "days": qsTr("in days"), "/s": qsTr("per second") })
    function named(title, unit, percent) {
        var u = percent ? unitNames["%"] : unitNames[unit || ""]
        if (!u) return title
        // A title that already says it ("Clicks per second") gets no second "per second".
        if (String(title).toLowerCase().indexOf(u.replace(/^in /, "").toLowerCase()) >= 0) return title
        return qsTr("%1, %2").arg(title).arg(u)
    }
    // A number with its unit, as rows and captions write it: "130 ms", "40%", "90°", "1.5×".
    function withUnit(n, unit) {
        if (!unit) return String(n)
        return unit === "%" || unit === "/s" || unit === "°" || unit === "×" ? n + unit : n + " " + unit
    }
    // What a slider, stepper or number field adds to its name for a screen reader, which reads the
    // bare number as the value (and the unit from the name): the value in words only when they
    // say more than that ("Automatic", "40%" for 0.4), then Elite's default, in the words of the
    // caption under a changed setting ("Elite default: 32 px"), only when the value is not at it.
    // Never "Automatic. Elite default: Automatic".
    function controlDescription(words, value, defaultWords) {
        words = words === undefined || words === null ? "" : String(words)
        var dw = defaultWords === undefined || defaultWords === null ? "" : String(defaultWords)
        var m = /^(-?\d+(?:\.\d+)?)\s*(?:%|°|×|\/s|px|ms|pt|s|items|days)?$/.exec(words)
        var parts = []
        if (words !== "" && !(m && Number(m[1]) === Number(value))) parts.push(words)
        if (dw !== "" && dw !== words) parts.push(qsTr("Elite default: %1").arg(dw))
        return parts.join(". ")
    }
    function fmt(spec, x) {
        if (x === undefined || x === null) return ""
        if (spec.kind === "variant" || spec.kind === "menu") return structuredSummary(spec, x)
        if (spec.special && spec.kind === "int" && spec.special[String(Math.round(x))] !== undefined)
            return spec.special[String(Math.round(x))]     // "Automatic", "Never", "None"
        if (spec.percent) return Math.round(Number(x) * 100) + "%"
        var u = spec.unit ? (spec.unit === "%" || spec.unit === "/s" ? spec.unit : " " + spec.unit) : ""
        if (spec.kind === "double") {
            var span = (spec.max - spec.min)
            var d = span <= 2 ? 2 : (span <= 20 ? 1 : 0)
            return Number(x).toFixed(d) + u
        }
        if (spec.kind === "int") return Math.round(x) + u
        if (spec.kind === "color") return Css.words(x)      // "#5294E2", "White, 10% opaque"
        if (spec.kind === "string" && spec.items) return x === "" ? spec.noneLabel || qsTr("None") : itemInfo(spec.items, x).title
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
    // A list that holds its default's items, only in another order. ("10 items" on both sides would
    // hide that only the order changed.)
    function reordered(spec, x) {
        var d = spec["default"]
        if (spec.kind !== "strv" || spec.shortcut || !x || !d || x.length !== d.length) return false
        var a = Array.prototype.slice.call(x), b = Array.prototype.slice.call(d), moved = false
        for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) moved = true
        if (!moved) return false
        a.sort(); b.sort()
        for (i = 0; i < a.length; i++) if (a[i] !== b[i]) return false
        return true
    }
    // A changed value in words, for the line that sets it beside Elite's default. A reordered list
    // says so on its own ("Same 10 items, new order"): beside it, Elite's default adds nothing.
    function describeChanged(spec, x) {
        return reordered(spec, x) ? plural(qsTr("Same %n item(s), new order", "", x.length), x.length) : describe(spec, x)
    }
    // Elite's default in words, next to the value x: "the same 10 items, in another order".
    function describeDefault(spec, x) {
        if (reordered(spec, x)) return plural(qsTr("the same %n item(s), in another order", "", x.length), x.length)
        return describe(spec, spec["default"])
    }
    // A value in words: "On", "Bottom", "40%", "3 items".
    function describe(spec, x) {
        if (spec.kind === "bool") return x ? qsTr("On") : qsTr("Off")
        if (spec.kind === "choice") {
            for (var i = 0; i < spec.choices.length; i++) if (spec.choices[i][0] === x) return spec.choices[i][1]
            return String(x)
        }
        if (spec.kind === "strv" && spec.shortcut) return x && x.length ? x.map(accelText).join(", ") : qsTr("None")
        if (spec.kind === "strv") return x && x.length ? plural(qsTr("%n item(s)", "", x.length), x.length) : qsTr("None")
        if (spec.kind === "color") return Css.words(x)
        if (spec.kind === "string" && !spec.items) return x === "" ? qsTr("Empty") : String(x)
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
    // The words of a search, each with its other spelling: GNOME's settings are written in American
    // English, so "colour" finds "color" and "grey" finds "gray" (review round 10), and the other way.
    readonly property var spellings: [["colour", "color"], ["grey", "gray"], ["centre", "center"],
                                      ["behaviour", "behavior"], ["favourite", "favorite"]]
    function queryWords(q) {
        return String(q).toLowerCase().split(/\s+/).filter(function(w) { return w.length > 0 }).map(function(w) {
            var forms = [w]
            for (var i = 0; i < spellings.length; i++) {
                if (w.indexOf(spellings[i][0]) >= 0) forms.push(w.replace(spellings[i][0], spellings[i][1]))
                else if (w.indexOf(spellings[i][1]) >= 0) forms.push(w.replace(spellings[i][1], spellings[i][0]))
            }
            return forms
        })
    }
    // Whether text (in lower case) has every word of queryWords(), in either spelling.
    function hasWords(hay, words) {
        for (var w = 0; w < words.length; w++) {
            var forms = words[w], found = false
            for (var f = 0; f < forms.length && !found; f++) found = hay.indexOf(forms[f]) >= 0
            if (!found) return false
        }
        return true
    }
    // What a search finds: [{ module, named, hits: [{ section, spec }] }]. A module whose own name has every word
    // (named) is found itself, and its settings then only by what they say: "panel" finds Everbar once, not
    // each of its 173 settings. Otherwise a module's name helps to pick among settings: "wheelguard click".
    // Its id counts as its name: Everglass is still found by the one it had before, Fedora Glass.
    // Settings match by their name, description, key (as gsettings names it) and section. Those with the words
    // in their name come first, in each module and among the modules.
    function search(q) {
        var words = queryWords(q)
        var out = []
        if (!words.length) return out
        for (var i = 0; i < modules.length; i++) {
            var m = modules[i], name = (m.name + " " + m.id.replace(/-/g, " ") + " " + (m.alsoFind || "")).toLowerCase(), named = hasWords(name, words), first = [], rest = []
            for (var s = 0; s < m.sections.length; s++) {
                var sec = m.sections[s]
                for (var r = 0; r < sec.rows.length; r++) {
                    var row = sec.rows[r], title = row.title.toLowerCase()
                    var hay = title + " " + ((row.subtitle || "") + " " + (row.key || "") + " " + sec.title).toLowerCase()
                    if (!hasWords(named ? hay : hay + " " + name, words)) continue
                    var hit = { section: sec.title, spec: row }
                    if (hasWords(title, words)) first.push(hit); else rest.push(hit)
                }
            }
            if (named || first.length || rest.length)
                out.push({ module: m, named: named, titles: first.length, hits: first.concat(rest) })
        }
        out.forEach(function(g, i) { g.place = (g.named ? 0 : g.titles ? 100 : 200) + i })     // else in the sidebar's order
        return out.sort(function(a, b) { return a.place - b.place })
    }

    // The copies Elite took over: {id, name, yours, elite, versions, canRestore, back} each.
    function takeoverRows() { return takeoverEntries || [] }
}
