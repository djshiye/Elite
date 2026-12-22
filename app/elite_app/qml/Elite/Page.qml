import QtQuick
import QtQuick.Templates as T

// A scrolling page: a large title that hands over to the toolbar as it scrolls away, content
// at a comfortable reading width, an overlay scroll bar, and keyboard focus kept in view.
// A page may name an `aside`: what says where you are (its title, its switch, its preview). On a
// wide window (twoPane) that stays beside the content and in view while the content scrolls; on a
// narrower one it leads the page, in one column.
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
    readonly property bool beside: twoPane && paneRoom >= 1200 * Math.max(1, Theme.textScale)
    // What the content keeps, whatever the aside wants: a slider's row stays on one line (SettingRow).
    readonly property real bodyMin: 640 * Math.max(1, Theme.textScale)
    readonly property bool longBody: column.y + body.height > height      // the content beside it scrolls: an index helps
    property real asideWants: 0             // one that can't be drawn smaller (a preview at real size) may want more than its share
    readonly property real asideWidth: Math.round(Math.min(960, paneRoom - paneGap - bodyMin, Math.max(paneRoom * 0.42, asideWants)))
    readonly property real paneGap: Theme.s10
    // An aside taller than the view scrolls with the page until its end shows, then stays.
    readonly property real asideOverflow: Math.max(0, column.y + asideCol.height + Theme.s8 + bottomInset - height)
    readonly property real sidePadding: width < 600 ? Theme.s5 : Theme.s8
    property real maxColumnWidth: Theme.contentMaxWidth     // text and settings read best at this; a page with a picture may ask for more
    readonly property real columnWidth: beside ? asideWidth + paneGap + Math.min(paneRoom - asideWidth - paneGap, maxColumnWidth)
                                               : Math.min(paneRoom, maxColumnWidth)
    readonly property bool scrolled: contentY > 2
    readonly property bool compactTitle: {
        contentY
        if (!titleItem || !titleItem.visible) return true
        if (beside)     // it stays in view, unless its pane is taller than the view and has scrolled
            return Math.min(contentY, asideOverflow) > column.y + titleItem.mapToItem(asideCol, 0, titleItem.height).y - 6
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
            y: page.beside ? Math.max(0, page.contentY - page.asideOverflow) : 0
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
        scrollAnim.stop()
        contentY = to
        if (byKeys) focusGroup(i)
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

    T.ScrollBar.vertical: ScrollBar {}

    // Keyboard users: whatever takes focus inside the page scrolls into view.
    NumberAnimation { id: scrollAnim; target: page; property: "contentY"; duration: Theme.base; easing.type: Easing.OutCubic }
    function ensureVisible(item) {
        if (!item) return
        var p = item
        while (p && p !== page.contentItem) p = p.parent
        if (!p) return
        var top = item.mapToItem(page.contentItem, 0, 0).y
        var margin = Theme.s6
        var target = contentY
        if (page.beside && _within(item, asideCol)) {
            // The aside stays in view by itself; only one taller than the view has parts to scroll to.
            top -= asideCol.y
            var seen = Math.min(contentY, asideOverflow)
            if (top - margin < seen) target = Math.max(0, top - margin)
            else if (top + item.height + margin > seen + height - bottomInset)
                target = Math.min(asideOverflow, top + item.height + margin - height + bottomInset)
            else return
            glide(target)
            return
        }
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
    function glide(target) {
        if (Math.abs(target - contentY) < 1) return
        scrollAnim.stop()
        scrollAnim.to = target
        scrollAnim.start()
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
