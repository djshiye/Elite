import QtQuick
import QtQuick.Templates as T

// A scrolling page: a large title that hands over to the toolbar as it scrolls away, content
// at a comfortable reading width, an overlay scroll bar, and keyboard focus kept in view.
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
    readonly property real sidePadding: width < 600 ? Theme.s5 : Theme.s8
    property real maxColumnWidth: Theme.contentMaxWidth     // text and settings read best at this; a page with a picture may ask for more
    readonly property real columnWidth: Math.min(width - 2 * sidePadding, maxColumnWidth)
    readonly property bool scrolled: contentY > 2
    readonly property bool compactTitle: {
        contentY
        if (!titleItem || !titleItem.visible) return true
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

    Column {
        id: column
        x: Math.round((page.width - width) / 2)
        y: Theme.s4
        width: page.columnWidth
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
            id: body
            width: parent.width
            spacing: Theme.s8
        }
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
        var bottom = top + item.height
        var margin = Theme.s6
        var target = contentY
        if (top - margin < contentY) target = Math.max(0, top - margin)
        else if (bottom + margin > contentY + height - bottomInset)
            target = Math.min(Math.max(0, contentHeight - height), bottom + margin - height + bottomInset)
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
