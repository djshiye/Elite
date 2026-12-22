import QtQuick

// Long lists of settings in groups, each group on a card: search results (grouped by module)
// and All settings (grouped by section). Built for speed and for screen readers (review round 8):
// - A row is made only when it comes near the view, or next to the row with focus, so a list of
//   207 settings makes about a screenful. The others wait as space of about their height, on the
//   card, and are made, a few each frame, as the view comes near them. The last screenful is made
//   too, after the rows near the view, and kept: Shift+Tab into a list from past its end then lands
//   on a made row, which a screen reader reads at once (review round 10: 1.3 to 1.9 s later while
//   that row and the screen around it were made, every control in them reaching the reader first).
//   Rows the view has left far behind are let go again, a few each frame, and made rows away from
//   the view are not drawn, so a long page scrolled to its end costs no more to draw, hold or
//   filter than one just opened.
// - When the list changes, the rows still in it are kept as they are; only rows that leave go and
//   only new ones are made. The view stays where it is.
// - Tab still reaches every row, in order: a row not made yet takes focus for an instant, is made
//   at once and passes focus to its first control (its last, with Shift+Tab). It is not a stop a
//   screen reader hears.
// - Each row's control says where it is ("3 of 207") after what it says itself, and each card is
//   a group named after what it holds, so a screen reader says it once on the way in.
// show(groups) sets the list: [{ id, title, mid, rows: [{ mid, key, spec, context }] }].
Column {
    id: list
    property Page flick: null               // the page that scrolls
    property bool moduleGroups: false       // search: a group per module, with its icon and count
    readonly property int total: _total
    readonly property int groupCount: groups.count
    property int _total: 0
    width: parent ? parent.width : 0
    spacing: Theme.s8

    // ---- where the view is, in this list's own coordinates ----
    readonly property real offset: {        // the list's top in the page's content
        var y = 0
        for (var p = list; p && flick && p !== flick.contentItem; p = p.parent) y += p.y
        return y
    }
    readonly property real viewHeight: flick ? flick.height : 700

    // ---- for the page's index: where a group starts, and focus on its first row ----
    function groupTop(i) { var g = groupRep.itemAt(i); return g ? offset + g.y : 0 }
    function focusGroup(i) {
        var g = groupRep.itemAt(i), sl = g ? g.slots.itemAt(0) : null
        if (sl) focusSlot(sl)
    }
    function focusSlot(sl) {                // the row's first control, made if it isn't yet
        _enterDir = 1
        sl.forceActiveFocus(Qt.TabFocusReason)
    }

    // ---- making the rows near the view: a screen above and a screen below what is shown ----
    // ---- and letting go of rows far from it: past a screen and a half above or below ----
    // Asked for after layout (a row's place is known only once its card has laid it out), at most
    // every 20 ms while scrolling. Asked for bottom first: Qt makes the last one asked first, so
    // the rows at the top of the view come first.
    Timer { id: scanTimer; interval: 20; onTriggered: { interval = 20; list.scan() } }
    function requestScan() { if (!scanTimer.running) scanTimer.start() }
    // Focus came to a row far from the view (Shift+Tab from past the end, or a row not made yet): a
    // screen reader is about to read it. Rows made around it now would reach the reader first, with
    // every control in them, and hold its reading back over a second; so they wait a moment.
    function quiet() { scanTimer.interval = 400; scanTimer.restart() }
    Connections {
        target: list.flick
        ignoreUnknownSignals: true
        function onContentYChanged() { list.requestScan() }
        function onHeightChanged() { list.requestScan() }
    }
    onHeightChanged: requestScan()
    onYChanged: requestScan()
    onVisibleChanged: if (visible) requestScan()
    function scan() {
        if (!flick || !visible) return
        var c = flick.contentItem, from = flick.contentY - viewHeight, to = flick.contentY + 2 * viewHeight
        var want = []
        for (var g = 0; g < groupRep.count; g++) {
            var grp = groupRep.itemAt(g)
            if (!grp || (g > 0 && grp.y <= 0)) continue           // not laid out yet
            var gy = grp.mapToItem(c, 0, 0).y
            if (gy > to) break
            if (gy + grp.height < from) continue
            for (var i = 0; i < grp.slots.count; i++) {
                var sl = grp.slots.itemAt(i)
                if (!sl || (i > 0 && sl.y <= 0)) continue
                var y = gy + grp.cardTop + sl.y
                if (y > to) break
                if (!sl.asked && y + sl.height > from) want.push(sl)
            }
        }
        for (var k = want.length - 1; k >= 0; k--) want[k].make()
        // The last screenful (see the top), from the end back. Asked for first, so made last.
        var tail = height - viewHeight, end = []
        for (var g2 = groupRep.count - 1; g2 >= 0; g2--) {
            var last = groupRep.itemAt(g2)
            if (!last || (g2 > 0 && last.y <= 0)) break           // not laid out yet: the next scan
            if (last.y + last.height <= tail) break
            for (var j = last.slots.count - 1; j >= 0; j--) {
                var ts = last.slots.itemAt(j)
                if (!ts || (j > 0 && ts.y <= 0)) break
                if (last.y + last.cardTop + ts.y + ts.height <= tail) break
                end.push(ts)
            }
        }
        for (var t = 0; t < tailSlots.length; t++) if (tailSlots[t] && tailSlots[t].parent) tailSlots[t].inTail = false
        for (var e = 0; e < end.length; e++) { end[e].inTail = true; if (!end[e].asked) end[e].make() }
        tailSlots = end
        // Rows far from the view go, six at a time, unless focus is on or next to them, or was on
        // them last (a menu or editor opened from a row has focus while the row waits), or every
        // row was asked for (makeAll), or a sheet is open: the page can't move under it, and an
        // editor sheet is its row's and would go with it. Their height stays, so nothing on screen
        // moves.
        // Made rows far from the view are not drawn (opacity 0 on their Loader: the scene graph skips
        // them, while a screen reader still reaches every control, as Qt reads only an item's own
        // opacity). The last screenful, made at the start, then costs nothing to draw.
        var nearFrom = flick.contentY - viewHeight, nearTo = flick.contentY + 2 * viewHeight
        for (var d = 0; d < made.length; d++) {
            var ds = made[d]
            if (!ds || !ds.parent || !ds.asked) continue
            var dTop = ds.mapToItem(c, 0, 0).y
            ds.near = dTop + ds.height >= nearFrom && dTop <= nearTo
        }
        if (holdAll || Store.sheets > 0) return
        var keepFrom = flick.contentY - 1.5 * viewHeight, keepTo = flick.contentY + 2.5 * viewHeight
        var left = [], gone = 0
        for (var m = 0; m < made.length; m++) {
            var ms = made[m]
            if (!ms || !ms.parent || !ms.asked) continue        // left the list, or let go already
            var top = ms.mapToItem(c, 0, 0).y
            if (gone < 6 && !ms.held && !ms.making && (top + ms.height < keepFrom || top > keepTo)) { ms.unmake(); gone++ }
            else left.push(ms)
        }
        made = left
        if (gone === 6) requestScan()                            // more may be waiting
    }
    property var made: []                   // the slots whose row is made (or being made)
    // A row is never let go half made. Qt counts every object it is making, and a row's controls start
    // their parts (background, content) as the row is made and finish them as it completes: a row whose
    // making was dropped half way (its Loader let go, or destroyed with its card or page) leaves that
    // count up for good, and at quit Qt warns "There are still 1 items in the process of being created
    // at engine destruction". So rows still being made are finished first: by scan, which lets go only
    // rows already made; by show(), for rows leaving the list; and by the page, before it is released.
    function finishMaking() {
        for (var i = 0; i < made.length; i++) if (made[i] && made[i].parent) made[i].finish()
    }
    property var tailSlots: []              // the slots of the last screenful, kept made
    property bool holdAll: false            // makeAll() asked for every row: none goes until the rows change
    Connections {                           // the last sheet closed: rows the view has left can go now
        target: Store
        function onSheetsChanged() { if (Store.sheets === 0) list.requestScan() }
    }

    // ---- the row with focus (its place, from 1), and the one before it ----
    property int focusPos: 0
    property int prevPos: 0
    Connections {
        target: list.Window.window
        ignoreUnknownSignals: true
        function onActiveFocusItemChanged() {
            var w = list.Window.window, p = 0
            for (var it = w ? w.activeFocusItem : null; it; it = it.parent)
                if (it.rowSlotOf === list) { p = it.pos; break }
            if (p === list.focusPos) return
            // Focus came into the list far from the view (from past its end, say): the view is about
            // to jump there, and the reader to read the row; rows made and let go around it wait.
            if (p > 0 && list.focusPos === 0 && list.flick) {
                var top = it.mapToItem(list.flick.contentItem, 0, 0).y
                if (top < list.flick.contentY - list.viewHeight || top > list.flick.contentY + 2 * list.viewHeight) list.quiet()
            }
            list.prevPos = list.focusPos
            list.focusPos = p
        }
    }
    // When the list changes under the row with focus and that row goes, focus goes to the row now
    // in its place (the last one, if the list got shorter), never to the window. With no rows left
    // the page says where it goes (focusDropped).
    signal focusDropped()
    // Makes the row for a setting at once (rows are otherwise made as the view comes near them),
    // for a caller that needs the row itself. Returns it, or null when the list doesn't have it.
    function makeRow(key) {
        for (var g = 0; g < groupRep.count; g++) {
            var grp = groupRep.itemAt(g)
            if (!grp) continue
            for (var i = 0; i < grp.slots.count; i++) {
                var sl = grp.slots.itemAt(i)
                if (sl && sl.spec && sl.spec.key === key) { sl.makeNow(); return sl.row }
            }
        }
        return null
    }
    // Makes every row at once and keeps them all until the rows change, for a caller that needs
    // them all (a test that opens every editor). A person never needs it: rows come as the view
    // comes near them, and go once it has left them far behind.
    function makeAll() {
        holdAll = true
        for (var g = 0; g < groupRep.count; g++) {
            var grp = groupRep.itemAt(g)
            if (!grp) continue
            for (var i = 0; i < grp.slots.count; i++) {
                var sl = grp.slots.itemAt(i)
                if (sl) sl.makeNow()
            }
        }
    }
    // Focus came to the row at `pos` from below it: from the row after, or from past the list's end.
    function cameBack(pos) { return prevPos > pos || (prevPos === 0 && pos > 1 && pos === total) }
    property int _enterDir: 0               // 1: the next row entered starts at its first control
    function slotAt(pos) {
        for (var g = 0; g < groupRep.count; g++) {
            var grp = groupRep.itemAt(g)
            if (!grp) continue
            for (var i = 0; i < grp.slots.count; i++) {
                var sl = grp.slots.itemAt(i)
                if (sl && sl.pos === pos) return sl
            }
        }
        return null
    }
    function _refocus(pos) {
        var w = list.Window.window
        if (!w || (w.activeFocusItem && w.activeFocusItem !== w.contentItem)) return   // focus went on by itself
        if (total === 0) { focusDropped(); return }
        var sl = slotAt(Math.min(pos, total))
        if (!sl) return
        _enterDir = 1
        sl.forceActiveFocus(Qt.TabFocusReason)
    }

    // ---- data ----
    ListModel { id: groups }
    // "module:key" -> its row from the module data. Kept, also when the row leaves the list: Qt before 6.11.2
    // mixes up what an object holds once many of its keys were deleted and added again (a filter typed and
    // cleared), and a row then has no setting, or another one's.
    property var specs: ({})
    property var heights: ({})              // rows already made: their height, by "module:key|context|width|text size"

    property var groupRows: ({})            // group id -> the rows its card shows (each card reads its own)
    function show(next) {
        holdAll = false
        var hadFocus = focusPos
        var total = 0, uids = {}, cards = {}, pos = 0
        for (var g = 0; g < next.length; g++) {
            var src = next[g].rows, rows = []
            for (var r = 0; r < src.length; r++) {
                var x = src[r], uid = x.mid + ":" + x.key
                specs[uid] = x.spec
                uids[uid] = true
                rows.push({ uid: uid, mid: x.mid, context: x.context || "", pos: ++pos,
                            last: r === src.length - 1, est: estimate(x) })
            }
            cards[next[g].id] = rows
            total += rows.length
        }
        _total = total
        groupRows = cards
        for (var f = 0; f < made.length; f++)                                      // see finishMaking()
            if (made[f] && made[f].parent && !uids[made[f].uid]) made[f].finish()
        made = made.filter(function(m) { return m && m.parent && uids[m.uid] })   // rows leaving go with their slots
        // Cards made now (or later, when the page is made in the background) fill themselves.
        _sync(groups, next.map(function(g) {
            return { gid: g.id, title: g.title, mid: g.mid || "", count: g.rows.length }
        }), "gid")
        for (var i = 0; i < groupRep.count; i++) {
            var item = groupRep.itemAt(i)
            if (item) item.fill()
        }
        requestScan()
        if (hadFocus > 0 && focusPos === 0) _refocus(hadFocus)
    }

    // Brings a ListModel in line with `next` (objects with the same roles, `key` unique): removes
    // what left, inserts what is new where it goes, updates what changed, keeps the rest as it is.
    function _sync(model, next, key) {
        var want = {}
        for (var i = 0; i < next.length; i++) want[next[i][key]] = true
        var j = model.count - 1
        while (j >= 0) {
            if (want[model.get(j)[key]]) { j--; continue }
            var from = j
            while (from > 0 && !want[model.get(from - 1)[key]]) from--
            model.remove(from, j - from + 1)
            j = from - 1
        }
        if (model.count === 0) { if (next.length) model.append(next); return }
        var k = 0
        while (k < next.length) {
            if (k < model.count && model.get(k)[key] === next[k][key]) {
                var cur = model.get(k), n = next[k]
                for (var role in n) if (role !== key && cur[role] !== n[role]) model.setProperty(k, role, n[role])
                k++
                continue
            }
            var run = [next[k]]
            while (k + run.length < next.length
                   && !(k < model.count && model.get(k)[key] === next[k + run.length][key]))
                run.push(next[k + run.length])
            model.insert(k, run)
            k += run.length
        }
    }

    // About the height a row will have: exact once one like it has been made (same row, context,
    // width and text size), else from what it shows (measured: within 18 px for all but lists).
    readonly property int rowWidth: Math.round(width)
    function heightKey(uid, context) { return uid + "|" + (context !== "" ? 1 : 0) + "|" + rowWidth + "|" + Theme.textScale }
    function estimate(x) {
        var known = heights[heightKey(x.mid + ":" + x.key, x.context || "")]
        if (known) return known
        var s = x.spec, cap = Theme.lineHeight(Theme.captionSize) + 2
        var text = (x.context ? cap : 0) + Theme.lineHeight(Theme.bodySize) + (s.subtitle ? cap : 0)
        if (s.kind === "strv") {
            var n = (Store.value(x.mid, s.key) || []).length
            return Math.round(text + Theme.s2 + 2 * Theme.s3 + 4 + Theme.controlHeight + 12 + (n ? 54 * n - 36 : 0))
        }
        return Math.round(2 * Theme.s3 + 4 + Math.max(s.kind === "bool" ? 26 : Theme.controlHeight, text))
    }
    // A row above the view that changes height (made, or its text grew) would push what is on
    // screen down: the view moves with it instead.
    function keepPlace(slotTop, delta) {
        if (!flick || Math.abs(delta) < 0.5) return
        if (slotTop + offset < flick.contentY - 0.5) flick.follow(delta)
    }

    Repeater {
        id: groupRep
        model: groups
        delegate: Column {
            id: grp
            required property int index
            required property string gid
            required property string title
            required property string mid
            required property int count
            property ListModel rows: ListModel {}
            readonly property alias slots: slotRep
            readonly property real cardTop: card.y
            function fill() { list._sync(rows, list.groupRows[gid] || [], "uid") }
            Component.onCompleted: fill()
            width: list.width
            spacing: Theme.s2
            Accessible.role: Accessible.Grouping
            Accessible.name: list.moduleGroups
                ? qsTr("%1, %2").arg(title).arg(Store.plural(qsTr("%n result(s)", "", count), count))
                : title

            Row {   // search: the module, its icon and how many it found
                visible: list.moduleGroups
                spacing: Theme.s2
                leftPadding: Theme.s1
                ModuleIcon {
                    module: list.moduleGroups ? Store.module(grp.mid) : null
                    size: 20
                    visible: module !== null
                    anchors.verticalCenter: parent.verticalCenter
                }
                Label {
                    text: grp.title
                    strong: true
                    anchors.verticalCenter: parent.verticalCenter
                    Accessible.role: Accessible.Heading
                }
                Label {
                    text: Store.plural(qsTr("%n result(s)", "", grp.count), grp.count)
                    role: "caption"; dim: true
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
            Heading {   // All settings: the section's name
                visible: !list.moduleGroups && grp.title !== ""
                text: grp.title
                role: "body"
                strong: true
                leftPadding: Theme.s1
                width: parent.width
            }
            Card {
                id: card
                width: parent.width
                height: col.height
                Column {
                    id: col
                    width: parent.width
                    Repeater {
                        id: slotRep
                        model: grp.rows
                        delegate: Item {
                            id: slot
                            required property int index
                            required property string uid
                            required property string mid
                            required property string context
                            required property int pos
                            required property bool last
                            required property real est
                            readonly property Item rowSlotOf: list
                            readonly property Item row: maker.item
                            readonly property var spec: list.specs[uid]
                            width: col.width
                            // Made once: its own height, kept when it is let go again.
                            property real keptHeight: 0
                            height: row ? row.height : (keptHeight > 0 ? keptHeight : est)
                            readonly property real topInList: grp.y + card.y + y
                            readonly property bool pinned: list.focusPos > 0 && Math.abs(pos - list.focusPos) <= 1
                            property bool inTail: false     // in the last screenful (scan): made and kept
                            property bool near: true        // near the view (scan): drawn
                            readonly property bool held: pinned || inTail || (list.focusPos === 0 && pos === list.prevPos)
                            // Made when the view comes near (scan) or focus does; let go when the view
                            // has left it far behind (scan). Next to the row with focus, or with focus
                            // itself, it is made at once and kept.
                            readonly property bool asked: maker.active
                            readonly property bool making: maker.status === Loader.Loading
                            // Made at once, if it is still being made (see finishMaking()).
                            function finish() { if (making) maker.asynchronous = false }
                            function make() { if (!maker.active) list.made.push(slot); maker.active = true }
                            function makeNow() {
                                if (!maker.active) list.made.push(slot)
                                maker.asynchronous = false
                                maker.active = true
                            }
                            function unmake() {
                                maker.active = false
                                maker.asynchronous = Qt.binding(function() { return !(slot.pinned || slot.activeFocus) })
                                activeFocusOnTab = true             // a Tab stop again until it is made
                            }
                            onPinnedChanged: if (pinned) make()
                            Component.onCompleted: if (pinned) make()
                            // Not made yet: a Tab stop of its own, so Tab never skips it (no screen
                            // reader hears it: it has no accessible role). Once made, its controls
                            // are the stops. Qt refuses to drop the stop while the slot itself has
                            // focus, so it is dropped when focus moves on (a binding would be
                            // refused once and never tried again: Shift+Tab then looped on it).
                            activeFocusOnTab: true
                            function dropStop() { if (row && !activeFocus && activeFocusOnTab) activeFocusOnTab = false }
                            onRowChanged: dropStop()
                            Loader {
                                id: maker
                                width: parent.width
                                active: false
                                asynchronous: !(slot.pinned || slot.activeFocus)
                                opacity: slot.near || slot.pinned || slot.activeFocus ? 1 : 0
                                sourceComponent: rowC
                            }
                            onActiveFocusChanged: if (activeFocus) { if (!maker.active) list.quiet(); make(); Qt.callLater(enter) } else dropStop()
                            // Focus came to the row before it was made: it is made now (the
                            // Loader above finishes at once), and focus goes on to its first
                            // control, or its last when it came back from the row after.
                            function enter() {
                                var dir = list._enterDir
                                list._enterDir = 0
                                if (!activeFocus || !row) return
                                var back = dir ? dir < 0 : list.cameBack(pos)
                                var first = null, lastIn = null
                                for (var it = slot.nextItemInFocusChain(true), n = 0; it && n < 200; it = it.nextItemInFocusChain(true), n++) {
                                    var p = it
                                    while (p && p !== row) p = p.parent
                                    if (!p) break
                                    if (!first) first = it
                                    lastIn = it
                                }
                                var to = back ? lastIn : first
                                if (to) to.forceActiveFocus(back ? Qt.BacktabFocusReason : Qt.TabFocusReason)
                            }
                            property real lastHeight: est
                            onHeightChanged: {
                                list.keepPlace(topInList, height - lastHeight)
                                lastHeight = height
                                if (row) {
                                    list.heights[list.heightKey(uid, context)] = height
                                    keptHeight = height
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Component {
        id: rowC
        SettingRow {
            readonly property Item slot: parent ? parent.parent : null
            moduleId: slot ? slot.mid : ""
            spec: slot ? slot.spec : ({ kind: "", title: "", key: "" })
            context: slot ? slot.context : ""
            last: slot ? slot.last : true
            note: slot ? qsTr("%1 of %2").arg(slot.pos).arg(list.total) : ""
            // Entered from below (Shift+Tab from the row after, or from past the end): known before
            // focus comes, and kept while it stays, so what the row says doesn't change under it.
            noteAtEnd: slot ? (slot.pos === list.focusPos ? list.cameBack(slot.pos) : list.focusPos > 0 ? slot.pos < list.focusPos
                                                                                      : slot.pos === list.total && list.total > 1)
                            : false
        }
    }
}
