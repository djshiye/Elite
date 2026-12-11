import QtQuick
import QtQuick.Templates as T

// The sidebar: search, then the pages and the nine modules grouped by what they shape.
// It is the window's functional layer: see-through glass when the desktop is blurred
// behind the window, solid otherwise. One Tab stop for the list; Up and Down move in it.
Item {
    id: side
    property string current: "overview"           // overview, updates, or a module id
    property alias searchText: search.text
    property string buttonLayout: "appmenu:close"
    property bool showLeftButtons: buttonLayout.split(":")[0].split(",").some(function(n) { return n === "close" || n === "minimize" || n === "maximize" })
    property string hoverModule: ""                // linked highlight with the Overview map
    property bool maximized: false                 // the window fills the screen or a tile
    signal navigate(string page)
    signal hovered(string id)
    signal closeRequested()
    signal minimizeRequested()
    signal maximizeRequested()
    signal moveRequested()
    readonly property int rev: Store.revision
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Sidebar")

    // The top strip moves the window, like the toolbar beside it (buttons on the left sit here).
    MoveArea {
        width: parent.width
        height: Theme.toolbarHeight
        visible: side.showLeftButtons
        onMoveRequested: side.moveRequested()
        onMaximizeRequested: side.maximizeRequested()
    }
    WindowButtons {
        id: leftButtons
        visible: side.showLeftButtons
        layout: side.buttonLayout
        side: "left"
        maximized: side.maximized
        x: Theme.s4
        y: (Theme.toolbarHeight - 24) / 2
        onCloseRequested: side.closeRequested()
        onMinimizeRequested: side.minimizeRequested()
        onMaximizeRequested: side.maximizeRequested()
    }

    SearchField {
        id: search
        x: Theme.s3
        width: parent.width - 2 * Theme.s3
        y: side.showLeftButtons ? Theme.toolbarHeight : (Theme.toolbarHeight - height) / 2 + 2
        hint: qsTr("Search settings")
        objectName: "sidebarSearch"
    }
    // Ctrl+F: into the search field, with what is there selected so typing replaces it.
    function focusSearch() {
        search.forceActiveFocus(Qt.ShortcutFocusReason)
        search.selectAll()
    }
    readonly property bool searchFocused: search.activeFocus

    ListModel { id: entries }
    function rebuild() {
        entries.clear()
        entries.append({ kind: "page", eid: "overview", title: qsTr("Overview"), glyph: "monitor", group: "" })
        entries.append({ kind: "page", eid: "updates", title: qsTr("Updates"), glyph: "arrow-down-to-line", group: "" })
        for (var i = 0; i < Store.modules.length; i++) {
            var m = Store.modules[i]
            entries.append({ kind: "module", eid: m.id, title: m.name, glyph: "", group: m.group })
        }
        list.syncCurrent()
    }
    Component.onCompleted: rebuild()
    // The list's current row is the page on screen, however that page was opened: a row (click,
    // Return, Space), the arrows, Home and End, the map, search, a notification.
    onCurrentChanged: list.syncCurrent()

    ListView {
        id: list
        objectName: "sidebarList"
        anchors.top: search.bottom
        anchors.topMargin: Theme.s3
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.windowRadius
        x: Theme.s2
        width: parent.width - 2 * Theme.s2
        clip: true
        model: entries
        spacing: 2
        activeFocusOnTab: true
        keyNavigationEnabled: true
        boundsBehavior: Flickable.StopAtBounds
        // Set, never bound: a click or a key writes currentIndex too, and that write would end a
        // binding, leaving the list on the old row while another page shows (review round 5).
        currentIndex: 0
        function syncCurrent() {
            for (var i = 0; i < entries.count; i++)
                if (entries.get(i).eid === side.current) { if (currentIndex !== i) currentIndex = i; return }
        }
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Pages and modules")
        Keys.onReturnPressed: side.navigate(entries.get(currentIndex).eid)
        Keys.onSpacePressed: side.navigate(entries.get(currentIndex).eid)
        // Home and End go to the first and last row, as in any list: they open that page, and the
        // row follows the page on screen (syncCurrent).
        Keys.onPressed: function(e) {
            if ((e.key === Qt.Key_Home || e.key === Qt.Key_End) && entries.count > 0) {
                side.navigate(entries.get(e.key === Qt.Key_Home ? 0 : entries.count - 1).eid)
                e.accepted = true
            }
        }
        onCurrentIndexChanged: if (activeFocus) side.navigate(entries.get(currentIndex).eid)
        section.property: "group"
        section.criteria: ViewSection.FullString
        section.delegate: Item {
            required property string section
            width: list.width
            height: section === "" ? 0 : Theme.s6 + Theme.captionSize + 4
            visible: section !== ""
            Label {
                x: Theme.s2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Theme.s1
                text: parent.section
                role: "caption"
                strong: true
                dim: true
                color: Theme.fgDimOnChrome
                Accessible.role: Accessible.Heading
            }
        }
        delegate: T.ItemDelegate {
            id: item
            required property int index
            required property string kind
            required property string eid
            required property string title
            required property string glyph
            readonly property bool sel: side.current === eid
            readonly property var mod: kind === "module" ? Store.module(eid) : null
            readonly property string mstate: { side.rev; return mod ? Store.status(eid).state : "" }
            readonly property bool updateBadge: { side.rev; return eid === "updates" && Store.update.update_available === true }
            width: list.width
            height: Math.max(32, Math.round(Theme.lineHeight(Theme.bodySize)) + 12)
            focusPolicy: Qt.NoFocus
            hoverEnabled: true
            highlighted: sel
            Accessible.role: Accessible.ListItem
            Accessible.name: title + (mstate && mstate !== "on" ? ", " + stateWords.cur.text
                                      : (updateBadge ? ", " + qsTr("update ready") : ""))
            Accessible.selected: sel
            onClicked: side.navigate(eid)          // the row follows the page (syncCurrent)
            onHoveredChanged: side.hovered(hovered && mod ? eid : "")
            StatusLine { id: stateWords; visible: false; Accessible.ignored: true; status: item.mstate || "on" }

            background: Rectangle {
                radius: Theme.radiusControl
                color: item.sel ? Theme.selectedRow
                     : (item.hovered || side.hoverModule === item.eid ? Theme.hover : "transparent")
                Behavior on color { ColorAnimation { duration: Theme.fast } }
            }
            contentItem: Item {
                Item {
                    id: lead
                    width: 20; height: 20
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    ModuleIcon {
                        visible: item.mod !== null
                        module: item.mod
                        size: 20
                        muted: item.mstate === "off" || item.mstate === "not-installed"
                    }
                    Icon {
                        visible: item.mod === null
                        anchors.centerIn: parent
                        name: item.glyph
                        size: 18
                        color: item.sel ? Theme.fg : Theme.fgDimOnChrome
                    }
                }
                Label {
                    anchors.left: lead.right
                    anchors.leftMargin: Theme.s3 - 2
                    anchors.right: acc.left
                    anchors.rightMargin: Theme.s2
                    anchors.verticalCenter: parent.verticalCenter
                    text: item.title
                    strong: item.sel
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    Accessible.ignored: true
                }
                Row {
                    id: acc
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.s2
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.s1
                    Label {
                        visible: item.mstate === "off"
                        text: qsTr("Off")
                        role: "caption"
                        dim: true
                        color: Theme.fgDimOnChrome
                        wrapMode: Text.NoWrap
                        Accessible.ignored: true
                    }
                    Icon {
                        visible: item.mstate === "error" || item.mstate === "outdated" || item.mstate === "needs-relogin"
                                 || item.mstate === "not-installed" || item.mstate === "unknown"
                        name: item.mstate === "error" ? "circle-alert" : (item.mstate === "needs-relogin" ? "log-out" : "triangle-alert")
                        size: 16
                        weight: 2.2
                        color: item.mstate === "error" ? Theme.danger : Theme.warning
                    }
                    Rectangle {   // an update is ready: a dot, as GNOME marks news (a number would read as a count)
                        visible: item.updateBadge
                        width: 8; height: 8; radius: 4
                        anchors.verticalCenter: parent.verticalCenter
                        color: Theme.accentControl
                    }
                }
            }
        }
        // Keyboard focus: a ring around the current row.
        highlight: Item {
            Rectangle {
                anchors.fill: parent
                anchors.margins: -2
                radius: Theme.radiusControl + 2
                color: "transparent"
                border.width: 2
                border.color: Theme.focusRing
                visible: list.activeFocus
            }
        }
        highlightMoveDuration: Theme.reduceMotion ? 0 : 160
    }
}
