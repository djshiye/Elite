import QtQuick
import QtQuick.Templates as T

// A scrolling page: a large title that hands over to the toolbar as it scrolls away, content
// at a comfortable reading width, an overlay scroll bar, and keyboard focus kept in view.
// A page may name an `aside`: what says where you are (its title, its switch, its preview). On a
// wide window (twoPane) that stays beside the content and in view while the content scrolls; on a
// narrower one it leads the page, in one column. Neither pane moves the other: a click or a Tab stop
// in one leaves what is in view in the other where it is.
Flickable {
    id: page
    property string title: ""
    property string subtitle: ""            // one sentence under the large title
    property string subtitleIcon: ""        // a glyph before it, in the status colour
    property color subtitleColor: Theme.fgDim
    property string toolbarTitle: title
    property var toolbarModule: null        // module icon beside the compact title
    property bool largeTitle: true
    property Item titleItem: titleBlock     // when this scrolls away, the toolbar shows the title
    property real bottomInset: 0
    property string backTo: ""              // sub-page: where the toolbar's back button goes
    property string backLabel: ""
    default property alias content: body.data
    property alias aside: asideBody.data
    property bool twoPane: false            // the page wants its title and aside beside its content where there is room
    readonly property real paneRoom: width - 2 * sidePadding
    readonly property bool roomForTwo: twoPane && paneRoom >= 1200 * Math.max(1, Theme.textScale)
    property bool beside: false             // in two panes now (turn)
    onRoomForTwoChanged: turn()
    // What the content keeps, whatever the aside wants: a slider's row stays on one line (SettingRow).
    readonly property real bodyMin: 640 * Math.max(1, Theme.textScale)
    readonly property bool longBody: column.y + body.height > height      // the content beside it scrolls: an index helps
    property real asideWants: 0             // one that can't be drawn smaller (a preview at real size) may want more than its share
    readonly property real asideWidth: Math.round(Math.min(960, paneRoom - paneGap - bodyMin, Math.max(paneRoom * 0.42, asideWants)))
    readonly property real paneGap: Theme.s10
    // An aside taller than the view moves with the page as you scroll, as far as its own two ends: scrolling
    // down brings its end in view, scrolling up its start, wherever the content is. At the page's end, where
    // the content has nowhere to go, the wheel still moves one that grew there or that a jump left behind.
    readonly property real asideOverflow: beside ? Math.max(0, column.y + asideCol.height + Theme.s8 + bottomInset - height) : 0
    property real asideShift: 0             // how far it has moved up
    property real _lastY: 0
    property bool _own: false               // the page moves itself (jump): the aside stays
    property bool _byKeys: false            // the page glides to where a key asked for: the aside follows, as for the wheel
    onContentYChanged: {
        var by = _own || scrollAnim.running && !_byKeys ? 0 : contentY - _lastY
        _lastY = contentY
        if (asideOverflow === 0 && asideShift === 0) return
        if (by !== 0) asideAnim.stop()
        asideShift = _asideWithin(asideShift + by)
    }
    onAsideOverflowChanged: asideShift = _asideWithin(asideShift)
    function _asideWithin(shift) { return Math.max(0, Math.min(shift, asideOverflow, contentY)) }
    NumberAnimation { id: asideAnim; target: page; property: "asideShift"; duration: Theme.base; easing.type: Easing.OutCubic }
    function _moveAside(to) {
        asideAnim.stop()
        if (Theme.reduceMotion) { asideShift = to; return }
        asideAnim.to = to
        asideAnim.start()
    }
    WheelHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        blocking: false                     // it only looks on: the page scrolls as it always does
        onWheel: function(e) {
            page.held = null
            page._toEnd = false
            var by = -e.pixelDelta.y || -e.angleDelta.y / 120 * 24 * Application.styleHints.wheelScrollLines
            if (by <= 0 || page.asideShift >= page.asideOverflow || page.contentY < page.contentHeight - page.height - 1) return
            page._moveAside(Math.min(page.asideOverflow, (asideAnim.running ? asideAnim.to : page.asideShift) + by))
        }
    }
    readonly property real sidePadding: width < 600 ? Theme.s5 : Theme.s8
    property real maxColumnWidth: Theme.contentMaxWidth     // text and settings read best at this; a page with a picture may ask for more
    readonly property real columnWidth: beside ? asideWidth + paneGap + Math.min(paneRoom - asideWidth - paneGap, maxColumnWidth)
                                               : Math.min(paneRoom, maxColumnWidth)
    readonly property bool scrolled: contentY > 2
    readonly property bool compactTitle: {
        contentY
        if (!titleItem || !titleItem.visible) return true
        if (beside)     // it stays in view, unless its pane is taller than the view and has moved up
            return asideShift > column.y + titleItem.mapToItem(asideCol, 0, titleItem.height).y - 6
        var p = titleItem.mapToItem(contentItem, 0, titleItem.height)
        return contentY > p.y - 6
    }
    signal navigate(string target)
    // Put focus on the page's title (or its first control when it has none). byKeys: the move
    // came from the keyboard, so the focus ring shows.
    property Item focusHeading: heading     // pages with their own header name their title here
    function focusTitle(byKeys) {
        var h = focusHeading
        if (h && h.visible) {
            h.ring = byKeys
            h.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
            return h
        }
        var n = page.nextItemInFocusChain(true)
        if (n) n.forceActiveFocus(byKeys ? Qt.TabFocusReason : Qt.OtherFocusReason)
        return n
    }
    property alias headingItem: heading

    contentWidth: width
    contentHeight: column.y + column.height + Theme.s10 + bottomInset
    boundsBehavior: Flickable.StopAtBounds
    flickableDirection: Flickable.VerticalFlick
    // A desktop page scrolls with the wheel, the touchpad, the scroll bar and touch, never by
    // dragging with the mouse (GTK doesn't either): a mouse drag is for text and for reordering.
    acceptedButtons: Qt.NoButton
    pixelAligned: true
    clip: true
    Accessible.role: Accessible.Pane
    Accessible.name: title

    Item {
        id: column
        x: Math.round((page.width - width) / 2)
        y: Theme.s4
        width: page.columnWidth
        height: page.beside ? Math.max(asideCol.height, body.height) : body.y + body.height
        Column {
            id: asideCol
            y: page.beside ? Math.max(0, page.contentY - page.asideShift) : 0
            width: page.beside ? page.asideWidth : parent.width
            spacing: Theme.s6
            Column {
                id: titleBlock
                visible: page.largeTitle
                width: parent.width
                spacing: Theme.s1
                Heading {
                    id: heading
                    objectName: "pageHeading"
                    text: page.title
                    role: "large"
                    width: parent.width
                }
                Item {
                    width: parent.width
                    height: subLabel.implicitHeight
                    visible: page.subtitle !== ""
                    Icon {
                        id: subIcon
                        visible: page.subtitleIcon !== ""
                        name: page.subtitleIcon
                        size: Theme.bodySize + 2
                        weight: 2.2
                        color: page.subtitleColor
                        y: Math.round((Theme.lineHeight(Theme.bodySize) - height) / 2)
                    }
                    Label {
                        id: subLabel
                        x: subIcon.visible ? subIcon.width + Theme.s2 : 0
                        width: parent.width - x
                        text: page.subtitle
                        dim: true
                    }
                }
            }
            Column {
                id: asideBody
                visible: children.length > 0
                width: parent.width
                spacing: page.beside ? Theme.s6 : Theme.s8
            }
        }
        Column {
            id: body
            x: page.beside ? page.asideWidth + page.paneGap : 0
            y: page.beside || asideCol.height === 0 ? 0 : asideCol.height + (asideBody.visible ? Theme.s8 : Theme.s6)
            width: parent.width - x
            spacing: Theme.s8
        }
    }

    // ---- the groups on the page, for its index (PageIndex) ----
    // A page with an index says where each group starts (in the page's content), and gives focus to
    // a group's first control when the keyboard picked it.
    function groupTop(i) { return 0 }
    function focusGroup(i) {}
    property int pickedGroup: -1            // the one just picked: marked for as long as it stays where that put it
    property real pickedAt: 0               // which is this far below the top of the view
    function goToGroup(i, byKeys) {
        var top = groupTop(i), to = Math.min(Math.max(0, contentHeight - height), Math.max(0, top - Theme.s4))
        pickedAt = top - to
        pickedGroup = i
        // At once when it is far (no rush past everything between), and for the keyboard: focus goes to
        // the group's first control, which must be in view by then or the page would scroll for it instead.
        if (!byKeys && Math.abs(to - contentY) < height) { glide(to); return }
        jump(to)
        if (byKeys) focusGroup(i)
    }
    // Tab out of the index goes on to the group it marks, never back to the page's first setting: to the
    // first setting in view when that group began above it. False: nothing to go to, Tab does as usual.
    function tabFromIndex(i) {
        var top = groupTop(i)
        if (top >= contentY - 1 && top < contentY + height) { focusGroup(i); return true }
        var row = rowAt(contentY)
        if (row) focusRow(row)
        return row !== null
    }
    // The setting at `y` in the page's content, or the first one below it that is still in view.
    function rowAt(y) {
        var x = column.x + body.x + body.width / 2
        for (var at = y; at < y + height; at += Theme.s4) {
            var it = body
            while (it && it.spec === undefined) {       // a SettingRow has one, and so has its place in a RowList
                var p = contentItem.mapToItem(it, x, at)
                it = it.childAt(p.x, p.y)
            }
            if (it) return it
        }
        return null
    }
    function focusRow(row) {
        if (row.rowSlotOf) { row.rowSlotOf.focusSlot(row); return }
        var to = row.nextItemInFocusChain(true)
        if (to) to.forceActiveFocus(Qt.TabFocusReason)
    }
    function groupAt(count) {
        if (pickedGroup >= 0 && pickedGroup < count
            && (scrollAnim.running || Math.abs(groupTop(pickedGroup) - contentY - pickedAt) < Theme.s6)) return pickedGroup
        // The line that says which group is in view goes down the view as the page scrolls, so the
        // first group is marked at the start and the last one at the end.
        var line = contentY + height * Math.min(1, contentY / Math.max(1, contentHeight - height)), at = 0
        for (var i = 1; i < count; i++) if (groupTop(i) <= line) at = i
        return at
    }

    // ---- your place when the window changes size ----
    // Rows get higher or lower as their text wraps, and when the page goes from one pane to two, or back,
    // the settings move by the height of what was above them. What you were at stays where it was on screen:
    // the control with focus, or else the setting at the top of the view. A page still at its start opens
    // at its start. Whatever you do yourself in the meantime (scroll, pick a group, type a filter) comes first.
    property var held: null                 // { item, at, focus }: kept there while the new layout settles
    property real _tall: 0                  // the view's height before it changed
    onWidthChanged: if (!moving) hold()
    onHeightChanged: { if (!moving) hold(); _tall = height }
    onDragStarted: _byHand()
    function _byHand() {                    // the page is where your hand puts it: nothing else moves it now
        held = null
        _toEnd = false
        scrollAnim.stop()
    }
    function hold() {                       // called before anything has moved: positions follow at the next frame
        if (!held && visible) held = _place()
        if (held) keeper.reset()
    }
    function turn() {
        if (beside === roomForTwo) return
        hold()
        beside = roomForTwo
        if (held) _keepPlace(); else _put(0)
    }
    function _place() {
        var from = scrollAnim.running ? scrollAnim.to : contentY        // where the view is, or is on its way to
        var w = page.Window.window, f = w ? w.activeFocusItem : null
        if (f && _within(f, body)) {
            var y = f.mapToItem(contentItem, 0, 0).y - from
            if (y + f.height > 0 && y < (_tall || height) - bottomInset) return { item: f, at: y, focus: true }
        }
        var row = from > column.y + body.y ? rowAt(from) : null
        return row ? { item: row, at: row.mapToItem(contentItem, 0, 0).y - from, focus: false } : null
    }
    function _keepPlace() {
        if (!held || !_within(held.item, body)) return
        var at = held.at                    // in a view that got shorter, the control with focus stays in view
        if (held.focus) at = Math.min(at, Math.max(Theme.s6, height - bottomInset - Theme.s6 - held.item.height))
        _put(Math.max(0, Math.min(held.item.mapToItem(contentItem, 0, 0).y - at, contentHeight - height)))
    }
    FrameAnimation {                        // rows are laid out as a frame is drawn, and those take their time when busy
        id: keeper
        running: page.held !== null
        onTriggered: { page._keepPlace(); if (currentFrame > 3 && elapsedTime > 0.25) page.held = null }
    }
    onVisibleChanged: held = null

    T.ScrollBar.vertical: ScrollBar { onPressedChanged: if (pressed) page._byHand() }

    // ---- the keyboard ----
    // The arrows, Page Up, Page Down, Home and End scroll the page, unless the control with focus has a use for
    // them itself (a slider, a list, a text field): what it leaves comes up to here. App sends the keys on when
    // the focus isn't on the page. Focus stays where it is, and the next Tab brings it back into view.
    Keys.onPressed: function(event) { if (scrollKey(event)) event.accepted = true }
    function scrollKey(event) {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier | Qt.ShiftModifier)) return false
        var end = Math.max(0, contentHeight - height), screen = (height - bottomInset) * 0.85
        var by = event.key === Qt.Key_Down ? 48 : event.key === Qt.Key_Up ? -48
               : event.key === Qt.Key_PageDown ? screen : event.key === Qt.Key_PageUp ? -screen
               : event.key === Qt.Key_End ? end : event.key === Qt.Key_Home ? -end : 0
        if (!by || !end) return false
        var from = scrollAnim.running ? scrollAnim.to : contentY      // a key held down adds up
        var to = Math.round(Math.max(0, Math.min(end, from + by)))
        _toEnd = event.key === Qt.Key_End
        if (Math.abs(to - from) >= 1) _glideByKeys(to)
        else if (by > 0 && !scrollAnim.running && asideShift < asideOverflow)       // at the end, as with the wheel
            _moveAside(Math.min(asideOverflow, (asideAnim.running ? asideAnim.to : asideShift) + by))
        return true
    }
    function _glideByKeys(to) {
        held = null
        scrollAnim.stop()
        if (Theme.reduceMotion) { contentY = to; Qt.callLater(_onToEnd); return }
        _byKeys = true
        scrollAnim.to = to
        scrollAnim.start()
    }

    // A long list makes its last rows as they come into view, and the page grows with them, on a busy computer a while
    // after it got there; or a row turns out lower than the list took it for, and the end moves up. End goes on to the end
    // until nothing has changed for a second, or you do something yourself.
    property bool _toEnd: false
    onContentHeightChanged: if (_toEnd && !scrollAnim.running) Qt.callLater(_onToEnd)
    function _onToEnd() {
        if (!_toEnd) return
        settleEnd.restart()
        var end = Math.round(Math.max(0, contentHeight - height))
        if (Math.abs(end - contentY) >= 1) _glideByKeys(end)
    }
    Timer { id: settleEnd; interval: 1000; onTriggered: page._toEnd = false }

    // Keyboard users: whatever takes focus inside the page scrolls into view.
    NumberAnimation { id: scrollAnim; target: page; property: "contentY"; duration: Theme.base; easing.type: Easing.OutCubic; onFinished: page._onToEnd() }
    function ensureVisible(item) {
        if (!item) return
        var p = item
        while (p && p !== page.contentItem) p = p.parent
        if (!p) return
        var top = item.mapToItem(page.contentItem, 0, 0).y
        var margin = Theme.s6
        var target = contentY
        if (page.beside && _within(item, asideCol)) { _showInAside(top - asideCol.y, item.height + margin, margin); return }
        var bottom = top + item.height
        if (top - margin < contentY) target = Math.max(0, top - margin)
        else if (bottom + margin > contentY + height - bottomInset)
            target = Math.min(Math.max(0, contentHeight - height), bottom + margin - height + bottomInset)
        glide(target)
    }
    function _within(item, box) {
        for (var p = item; p; p = p.parent) if (p === box) return true
        return false
    }
    // The aside stays in view by itself: only one taller than the view has parts to move to, and it moves
    // alone. (Near the page's top it can't: it never starts lower than the content does.)
    function _showInAside(top, h, margin) {
        var to = asideShift
        if (top - margin < to) to = Math.max(0, top - margin)
        else if (top + h > to + height - bottomInset) to = Math.min(asideOverflow, top + h - height + bottomInset)
        if (Math.abs(to - asideShift) < 1) return
        if (to > contentY) { asideAnim.stop(); jump(to); asideShift = to; return }
        _moveAside(to)
    }
    function glide(target) {
        if (Math.abs(target - contentY) < 1) return
        if (Theme.reduceMotion) { jump(target); return }
        held = null
        scrollAnim.stop()
        _byKeys = false
        _toEnd = false
        scrollAnim.to = target
        scrollAnim.start()
    }
    function jump(y) {
        held = null
        _put(y)
    }
    function _put(y) {
        _toEnd = false
        scrollAnim.stop()
        _own = true
        contentY = y
        _own = false
    }
    function follow(by) {                   // rows above the view grew: what is on screen stays (RowList)
        _own = true
        contentY += by
        _own = false
    }
    Connections {
        target: page.Window.window
        ignoreUnknownSignals: true
        function onActiveFocusItemChanged() {
            var w = page.Window.window
            if (w && w.activeFocusItem) page.ensureVisible(w.activeFocusItem)
        }
    }
}
