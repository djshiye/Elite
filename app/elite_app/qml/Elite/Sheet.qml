import QtQuick
import QtQuick.Templates as T

// A modal sheet over the window: a solid surface (nothing is blurred inside the window),
// the glass edge, rim light and a deep shadow, over a dimmed window. Escape closes it.
T.Popup {
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
    id: sheet
    property string title
    property string subtitle: ""
    // Said by a screen reader when the sheet opens, after its title (what a sighted person takes in
    // at a glance before pressing anything).
    property string description: ""
    // While it is open the dialog's own description stays as it was: a screen reader reads a changed one out by itself,
    // next to what is announced. News (says) are announced here once instead, with the title if that changed too.
    property bool says: true                  // false: the sheet announces them in its own words, or has none
    property string read: description         // the dialog's description: as it was when the sheet came up
    property var told: ["", ""]               // the title and description said last
    onVisibleChanged: if (visible) { read = description; told = [title, description] }
    onDescriptionChanged: if (visible) teller.restart(); else read = description
    Timer {
        id: teller
        interval: 50                          // what changed with it is in it too
        onTriggered: {
            if (!sheet.opened) return         // onOpened comes back to it
            var was = sheet.told, now = [sheet.title, sheet.description]
            sheet.told = now
            if (sheet.says && now[1] !== was[1] && now[1] !== "")
                sheet.contentItem.Accessible.announce((now[0] !== was[0] ? now[0].replace(/[.?!]?$/, function(end) { return end || "." }) + " " : "") + now[1])
        }
    }
    // false: no title line (the About sheet starts with the app's own name); screen readers still
    // name the sheet by its title.
    property bool showTitle: true
    default property alias body: bodyCol.data
    property alias footer: footerRow.data
    property alias footerLeft: footerLeftRow.data
    property alias headerExtra: headerExtraRow.data
    property Item host: T.Overlay.overlay
    property real maxWidth: 520
    parent: host
    modal: true
    dim: true
    focus: true
    anchors.centerIn: parent
    width: Math.min(maxWidth, parent ? parent.width - 2 * Theme.s6 : maxWidth)
    height: Math.min(implicitHeight, parent ? parent.height - 2 * Theme.s6 : implicitHeight)
    padding: Theme.s6
    closePolicy: T.Popup.CloseOnEscape
    // Focus goes back where it was when the sheet closes (with its ring if it came from the keyboard).
    // A sheet opened from a menu goes back to the menu's button: returnTo(button, byKeys) first.
    property Item returnFocus: null
    property bool returnByKeys: false
    property bool returnSet: false
    function returnTo(item, byKeys) { returnFocus = item; returnByKeys = !!byKeys; returnSet = true }
    onAboutToShow: {
        Store.sheetOpened()
        var f = host ? host.Window.activeFocusItem : null
        if (!returnFocus) returnFocus = f
        if (!returnSet) returnByKeys = !!returnFocus && returnFocus.visualFocus === true
        returnSet = false
        deaf.restart()
    }
    // The second click of a double click on the button that opened it isn't an answer to what it asks.
    Timer { id: deaf; interval: 350 }
    onAboutToHide: Store.sheetClosed()
    onClosed: {
        var r = returnFocus, k = returnByKeys
        returnFocus = null
        Qt.callLater(function() {
            if (r && r.visible) { r.forceActiveFocus(k ? Qt.TabFocusReason : Qt.OtherFocusReason); return }
            // It is gone by now. A page that was asked for meanwhile has the focus already; when the sheet did what it was
            // for, it goes on to the button after it, or to the page's title.
            var win = sheet.host ? sheet.host.Window.window : null, f = win ? win.activeFocusItem : null
            if (f && f.visible && f !== win.contentItem) return
            var to = r ? r.nextItemInFocusChain(true) : null
            if (to) to.forceActiveFocus(k ? Qt.TabFocusReason : Qt.OtherFocusReason)
            else if (sheet.host && sheet.host.placeFocus) sheet.host.placeFocus(k)
        })
    }
    // Focus starts on firstFocus when the sheet names one, else on its first control, and the sheet is named by its title, so a screen
    // reader says "Extensions You Already Had, dialog" and then the control.
    property bool autoFocus: true
    property Item firstFocus: null
    onOpened: {
        if (autoFocus) Qt.callLater(focusFirst)
        teller.restart()
    }
    function focusFirst() {
        if (firstFocus && firstFocus.visible) { firstFocus.forceActiveFocus(Qt.TabFocusReason); return }
        var n = contentItem ? contentItem.nextItemInFocusChain(true) : null
        if (n && contentItem && isInside(n, contentItem)) n.forceActiveFocus(Qt.TabFocusReason)
    }
    function isInside(item, scope) { for (var p = item; p; p = p.parent) if (p === scope) return true; return false }
    Component.onCompleted: if (contentItem && contentItem.parent) {
        contentItem.parent.Accessible.name = Qt.binding(function() { return sheet.title })
        contentItem.parent.Accessible.role = Accessible.Dialog
        contentItem.parent.Accessible.description = Qt.binding(function() { return sheet.read })
    }

    // The window dims itself (rounded to the window); the overlay only blocks input.
    T.Overlay.modal: Item {}
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.base }
        NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.96; to: 1; duration: Theme.slow; easing.type: Easing.OutBack; easing.overshoot: 0.6 }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast }
        NumberAnimation { property: "scale"; to: Theme.reduceMotion ? 1 : 0.98; duration: Theme.fast }
    }
    background: Item {
        Rectangle {   // shadow, two cheap layers
            anchors.fill: parent
            anchors.margins: -1
            anchors.topMargin: 6
            anchors.bottomMargin: -14
            radius: Theme.radiusSheet + 4
            color: Theme.dropShadow
        }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusSheet
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
            Rectangle {
                anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: Theme.radiusSheet; rightMargin: Theme.radiusSheet; topMargin: Theme.hairline }
                height: Theme.hairline
                color: Theme.rim
                opacity: 0.6
            }
        }
    }
    // The title and the buttons stay put; only the body scrolls when the sheet is taller than the
    // window (large text, small windows), with a line at the edge that has more above or below it.
    contentItem: Item {
        id: frame
        Accessible.role: Accessible.Dialog
        Accessible.name: sheet.title
        Accessible.description: sheet.read
        // A body of text has nothing to Tab to: the arrow and page keys scroll it.
        Keys.onPressed: function(event) {
            var page = bodyFlick.height * 0.85, end = Math.max(0, bodyFlick.contentHeight - bodyFlick.height)
            var by = event.key === Qt.Key_Down ? 48 : event.key === Qt.Key_Up ? -48
                   : event.key === Qt.Key_PageDown ? page : event.key === Qt.Key_PageUp ? -page
                   : event.key === Qt.Key_End ? end : event.key === Qt.Key_Home ? -end : 0
            if (!by || !end) return
            bodyFlick.contentY = Math.max(0, Math.min(end, bodyFlick.contentY + by))
            event.accepted = true
        }
        readonly property real headGap: sheet.showTitle ? Theme.s5 : 0
        implicitHeight: head.height + headGap + bodyCol.implicitHeight + Theme.s5 + foot.height
        Item {
            id: head
            width: parent.width
            visible: sheet.showTitle
            height: visible ? Math.max(headCol.height, headerExtraRow.height) : 0
            Column {
                id: headCol
                width: parent.width - (headerExtraRow.width > 0 ? headerExtraRow.width + Theme.s4 : 0)
                spacing: Theme.s1
                Label { text: sheet.title; role: "headline"; width: parent.width; wrapMode: Text.Wrap; Accessible.role: Accessible.Heading }
                Label { text: sheet.subtitle; dim: true; width: parent.width; wrapMode: Text.Wrap; visible: text !== "" }
            }
            Row { id: headerExtraRow; anchors.right: parent.right; anchors.top: parent.top; spacing: Theme.s2 }
        }
        Flickable {
            id: bodyFlick
            // A focus ring's width past the body on every side, so rings at its edges aren't cut.
            x: -Theme.s1
            y: head.height + frame.headGap - Theme.s1
            width: parent.width + 2 * Theme.s1
            height: Math.max(0, frame.height - head.height - frame.headGap - foot.height - Theme.s5) + 2 * Theme.s1
            contentWidth: width
            contentHeight: bodyCol.implicitHeight + 2 * Theme.s1
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            acceptedButtons: Qt.NoButton          // wheel and touchpad scroll it; a mouse drag is for the controls
            Column { id: bodyCol; x: Theme.s1; y: Theme.s1; width: frame.width; spacing: Theme.s4 }
        }
        Rectangle {
            width: parent.width; height: Theme.hairline; y: bodyFlick.y + Theme.s1 - Theme.hairline
            color: Theme.divider
            visible: bodyFlick.contentY > 1
        }
        Rectangle {
            width: parent.width; height: Theme.hairline; y: bodyFlick.y + bodyFlick.height - Theme.s1
            color: Theme.divider
            visible: bodyFlick.contentY + bodyFlick.height < bodyFlick.contentHeight - 1
        }
        Item {
            id: foot
            // The buttons in one row; where that is wider than the sheet (large text), one under the other.
            readonly property real leftNeeds: needs(footerLeftRow)
            readonly property real rightNeeds: needs(footerRow)
            readonly property bool stacked: leftNeeds + rightNeeds + (leftNeeds > 0 && rightNeeds > 0 ? Theme.s4 : 0) > width
            function shown(row) { return Array.prototype.filter.call(row.children, function(b) { return b.visible }) }
            function needs(row) { return shown(row).reduce(function(w, b) { return w + (w > 0 ? Theme.s2 : 0) + b.implicitWidth }, 0) }
            onStackedChanged: [footerLeftRow, footerRow].forEach(function(row) {
                for (var i = 0; i < row.children.length; i++)
                    row.children[i].width = stacked ? Qt.binding(function() { return foot.width }) : undefined      // its own again
            })
            anchors.bottom: parent.bottom
            width: parent.width
            height: stacked ? footerRow.y + footerRow.height : Math.max(footerRow.height, footerLeftRow.height)
            Grid { id: footerLeftRow; columns: foot.stacked ? 1 : Math.max(1, foot.shown(this).length); spacing: Theme.s2 }
            Grid {
                id: footerRow
                anchors.right: parent.right
                y: foot.stacked && footerLeftRow.height > 0 ? footerLeftRow.height + Theme.s2 : 0
                columns: foot.stacked ? 1 : Math.max(1, foot.shown(this).length)
                spacing: Theme.s2
            }
        }
        MouseArea { anchors.fill: parent; visible: deaf.running; acceptedButtons: Qt.AllButtons }
    }
    // Tab never lands on a control hidden past the scrolled body's edge.
    Connections {
        target: sheet.visible && sheet.host ? sheet.host.Window.window : null
        function onActiveFocusItemChanged() { sheet.revealFocus() }
    }
    function revealFocus() {
        var w = host ? host.Window.window : null, f = w ? w.activeFocusItem : null
        if (!f || !isInside(f, bodyCol) || bodyFlick.contentHeight <= bodyFlick.height) return
        var p = f.mapToItem(bodyCol, 0, 0)
        var top = p.y - Theme.s3 + Theme.s1, bottom = p.y + f.height + Theme.s3 + Theme.s1
        // One taller than the body (a long list of commands) is read from its top.
        var tall = bottom - top > bodyFlick.height
        if (top < bodyFlick.contentY || tall && top > bodyFlick.contentY + bodyFlick.height / 2)
            bodyFlick.contentY = Math.max(0, Math.min(bodyFlick.contentHeight - bodyFlick.height, top))
        else if (!tall && bottom > bodyFlick.contentY + bodyFlick.height)
            bodyFlick.contentY = Math.min(bodyFlick.contentHeight - bodyFlick.height, bottom - bodyFlick.height)
    }
}
