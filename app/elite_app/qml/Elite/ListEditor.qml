import QtQuick
import QtQuick.Templates as T

// A list of values, one per row.
// The rows are one Tab stop: the arrow keys move between them, Delete removes the selected one
// and, in an ordered list, Alt+Up and Alt+Down move it. Each row also has its own buttons for the
// pointer; they are not Tab stops, so a long list doesn't cost thirty presses of Tab.
// Values that are ids (Tray Icons' icons, extensions, apps) show the name and icon the computer
// knows them by, and new ones are picked from a menu of what it knows, never typed. An id it
// doesn't know shows as it is, with the reason. Keyboard shortcuts show as key caps and are added
// by pressing them ("Add shortcut" listens for the next combination, Escape cancels).
// Any other list takes typed text, and its field is named after the list.
Column {
    id: root
    property var values: []
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said by the stop Tab enters by
    property bool placeAtEnd: false        // entered from below (Shift+Tab): its last stop says the place, not the list
    // The stop Shift+Tab enters by when the list has entries (null: the list itself).
    readonly property Item lastStop: shortcuts ? (recording ? null : addShortcut)
                                   : picker ? (pick.visible ? pick : null)
                                   : (addButton.enabled ? addButton : field)
    function placeOn(stop) { return values.length === 0 || (placeAtEnd && lastStop === stop) ? listPlace : "" }
    property bool shortcuts: false
    property string items: ""                // id lists: "trayicons-known", "extensions" or "apps"
    property bool ordered: false
    property bool recording: false
    // Lists of structured entries (Spawn's shortcuts, presets): the values are tokens, these
    // say what each one is and what can be added. A token may be in the list more than once.
    property var describe: null              // function(value) -> {title, caption, art, module, swatches}
    property var choiceList: null            // what the add menu offers, when not an id list
    property bool unique: true
    property bool canAdd: true
    property string addLabel: shortcuts ? qsTr("Add shortcut")
                                        : qsTr("Add to %1").arg(accessibleName.toLowerCase())
    readonly property bool picker: items !== "" || describe !== null
    readonly property int rev: Store.revision
    readonly property var choices: { rev; return choiceList !== null ? choiceList : items !== "" ? Store.itemChoices(items, values) : [] }
    readonly property string noneLeft: items === "trayicons-known" ? qsTr("Every icon Tray Icons has seen is in this list.")
                                     : items === "extensions" ? qsTr("Every installed extension is in this list.")
                                     : qsTr("Every installed app is in this list.")
    property int cur: 0                      // the selected row
    property bool keyboard: false            // the selection shows the focus ring only when reached by keys
    signal changed(var values)
    spacing: 0

    function commit(v) { values = v; changed(v) }
    function add(v) {
        if (!v || unique && values.indexOf(v) >= 0) return
        var l = values.slice(); l.push(v); commit(l)
    }
    function removeAt(i) {
        if (i < 0 || i >= values.length) return
        var l = values.slice(); l.splice(i, 1)
        cur = Math.max(0, Math.min(i, l.length - 1))
        var hadFocus = list.activeFocus
        commit(l)
        if (l.length === 0 && hadFocus) Qt.callLater(focusAdd)   // the rows are gone: go on to adding
    }
    function move(i, d) {
        var j = i + d
        if (i < 0 || j < 0 || j >= values.length) return
        moveTo(i, d > 0 ? j + 1 : j)
    }
    // Move row `from` into gap `gap` (0 is above the first row, values.length below the last),
    // and say where it went: "Steam moved to 2 of 10".
    function moveTo(from, gap) {
        var to = gap > from ? gap - 1 : gap
        if (from < 0 || from >= values.length || to < 0 || to >= values.length || to === from) return false
        var name = nameOf(values[from])
        var l = values.slice(), t = l.splice(from, 1)[0]
        l.splice(to, 0, t)
        cur = to
        commit(l)
        list.Accessible.announce(qsTr("%1 moved to %2 of %3").arg(name).arg(to + 1).arg(l.length))
        return true
    }
    // Dragging a row (ordered lists): the pointer's way to reorder. The keys keep Alt+Up and Alt+Down.
    property int dragFrom: -1                // the row being dragged
    property int dropAt: -1                  // the gap it would land in
    property real dragDy: 0                  // how far it has been dragged, in pixels
    readonly property int dropTo: dragFrom < 0 || dropAt < 0 ? -1 : dropAt > dragFrom ? dropAt - 1 : dropAt   // the row it would become
    function picked(v) {
        add(v)
        cur = Math.max(0, unique ? values.indexOf(v) : values.lastIndexOf(v))
        list.pointer = !pick.byKeys
        list.forceActiveFocus(Qt.OtherFocusReason)
    }
    function focusAdd() {
        var f = picker ? (choices.length > 0 ? pick : null) : shortcuts ? addShortcut : field
        if (f) f.forceActiveFocus(Qt.TabFocusReason)
    }
    function info(v) { return describe !== null ? describe(v) : items !== "" ? Store.itemInfo(items, v) : null }
    function nameOf(v) { return shortcuts ? Store.accelText(v) : picker ? info(v).title : v }

    // ---- the rows: one Tab stop ----------------------------------------------------------------
    FocusScope {
        id: list
        objectName: root.objectName !== "" ? root.objectName + "-rows" : ""
        property bool pointer: false         // focus is arriving from a click, not from Tab
        width: root.width
        height: rows.height
        visible: root.values.length > 0        // hidden when empty, so Tab passes it by
        activeFocusOnTab: true
        Accessible.role: Accessible.List
        // Its place goes in its name: Orca says a list's name on the way in (focus lands on an
        // entry inside it), never its description.
        Accessible.name: root.listPlace !== "" && !(root.placeAtEnd && root.lastStop)
                         ? qsTr("%1, %2").arg(root.accessibleName).arg(root.listPlace) : root.accessibleName
        Accessible.description: root.ordered
            ? qsTr("Delete removes the selected entry. Alt with the up or down arrow moves it.")
            : qsTr("Delete removes the selected entry.")
        onActiveFocusChanged: { root.keyboard = activeFocus && !pointer; pointer = false }
        Keys.onPressed: function(e) {
            var alt = (e.modifiers & Qt.AltModifier) !== 0
            if (e.key === Qt.Key_Up || e.key === Qt.Key_Down) {
                var d = e.key === Qt.Key_Up ? -1 : 1
                if (alt && root.ordered) root.move(root.cur, d)
                else root.cur = Math.max(0, Math.min(root.values.length - 1, root.cur + d))
            } else if (e.key === Qt.Key_Home) root.cur = 0
            else if (e.key === Qt.Key_End) root.cur = root.values.length - 1
            else if (e.key === Qt.Key_Delete || e.key === Qt.Key_Backspace) root.removeAt(root.cur)
            else return
            root.keyboard = true
            e.accepted = true
        }

        Column {
            id: rows
            width: parent.width
            Repeater {
                model: root.values
                Item {
                    id: entry
                    required property var modelData
                    required property int index
                    readonly property var inf: { root.rev; return root.info(modelData) }
                    readonly property string name: root.nameOf(modelData)
                    readonly property string caption: inf ? inf.caption : ""
                    readonly property bool selected: list.activeFocus && index === root.cur
                    width: rows.width
                    height: root.picker ? Math.max(Theme.controlHeight + 14, texts.implicitHeight + 14)
                                        : Theme.controlHeight + 4
                    focus: index === root.cur
                    readonly property bool lifted: root.dragFrom === index
                    // While a row is dragged, the rows between its old and new place step aside,
                    // so the gap shows where it will land.
                    readonly property real shift: {
                        var f = root.dragFrom, t = root.dropTo
                        if (f < 0 || lifted || t < 0) return 0
                        if (t < f && index >= t && index < f) return height
                        if (t > f && index > f && index <= t) return -height
                        return 0
                    }
                    z: lifted ? 2 : 0
                    transform: Translate {
                        y: entry.lifted ? root.dragDy : entry.shift
                        Behavior on y { enabled: !entry.lifted && root.dragFrom >= 0; NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
                    }
                    Accessible.role: Accessible.ListItem
                    Accessible.name: caption !== "" ? name + ", " + caption : name
                    Accessible.description: qsTr("%1 of %2").arg(index + 1).arg(root.values.length)
                    Accessible.focusable: true
                    Accessible.selected: selected

                    Rectangle {   // lifted while dragged: a raised card that follows the pointer
                        visible: entry.lifted
                        x: -Theme.s2; y: 4
                        width: parent.width + 2 * Theme.s2
                        height: parent.height - 4
                        radius: Theme.radiusControl
                        color: Theme.alpha(Theme.shade, Theme.dark ? 0.5 : 0.16)
                    }
                    Rectangle {
                        visible: entry.lifted
                        x: -Theme.s2; y: 1
                        width: parent.width + 2 * Theme.s2
                        height: parent.height - 2
                        radius: Theme.radiusControl
                        color: Theme.floating
                        border.width: Theme.hairline
                        border.color: Theme.edge
                    }
                    Rectangle {   // selected: a wash, plus the focus ring when reached by keys
                        id: wash
                        x: -Theme.s2
                        y: 2
                        width: parent.width + 2 * Theme.s2
                        height: parent.height - 4
                        radius: Theme.radiusControl
                        color: Theme.selectionWash
                        visible: entry.selected && !entry.lifted
                    }
                    FocusRing { target: wash; shown: entry.selected && root.keyboard }
                    MouseArea {
                        id: rowMouse
                        anchors.fill: parent
                        cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.ArrowCursor
                        DragHandler {   // ahead of the MouseArea: it takes over once the pointer moves
                            id: drag
                            enabled: root.ordered && root.values.length > 1
                            target: null
                            xAxis.enabled: false
                            onActiveChanged: {
                                if (active) {
                                    root.dragFrom = entry.index
                                    root.cur = entry.index
                                    root.dragDy = 0
                                } else {
                                    var from = root.dragFrom, gap = root.dropAt
                                    root.dragFrom = -1; root.dropAt = -1; root.dragDy = 0
                                    if (gap >= 0) root.moveTo(from, gap)
                                }
                            }
                            onCentroidChanged: {
                                if (!active) return
                                root.dragDy = centroid.scenePosition.y - centroid.scenePressPosition.y
                                var p = rows.mapFromItem(null, centroid.scenePosition.x, centroid.scenePosition.y)
                                root.dropAt = Math.max(0, Math.min(root.values.length, Math.round(p.y / entry.height)))
                            }
                        }
                        onPressed: {
                            root.cur = entry.index
                            if (list.activeFocus) { root.keyboard = false; return }
                            list.pointer = true
                            list.forceActiveFocus(Qt.MouseFocusReason)
                        }
                    }

                    Icon {   // ordered lists: the handle that says a row can be dragged
                        id: grip
                        visible: root.ordered && root.values.length > 1
                        x: -Theme.s1
                        anchors.verticalCenter: parent.verticalCenter
                        name: "grip-vertical"
                        size: 16
                        color: Theme.fgDim
                        HoverHandler { cursorShape: Qt.OpenHandCursor }
                    }
                    Item {   // the icon of an id: its module's tile, the app's icon, or an outline
                        id: art
                        x: grip.visible ? grip.x + grip.width + Theme.s2 : 0
                        visible: root.picker
                        width: root.picker ? 28 : 0
                        height: 28
                        anchors.verticalCenter: parent.verticalCenter
                        // an app: its real icon from the icon theme when the host has it, else a stand-in
                        readonly property bool app: !!entry.inf && !entry.inf.module && !!entry.inf.iconName
                        ModuleIcon {
                            visible: !!entry.inf && !!entry.inf.module
                            module: entry.inf ? entry.inf.module : null
                            size: 28
                        }
                        AppIcon {
                            visible: art.app
                            anchors.fill: parent
                            size: 28
                            iconName: art.app ? entry.inf.iconName : ""
                            standIn: art.app ? entry.inf.art : null
                            symbolicScale: 0.7
                            tintColor: Theme.fg
                        }
                        Rectangle {
                            visible: !!entry.inf && !entry.inf.module && !!entry.inf.art && !art.app
                            anchors.fill: parent
                            radius: 8
                            color: visible ? entry.inf.art[0] : "transparent"
                            border.width: entry.inf && entry.inf.glyphColor ? Theme.hairline : 0
                            border.color: Theme.edge
                            Icon { anchors.centerIn: parent; name: parent.visible ? entry.inf.art[1] : ""; size: 16; weight: 2.2; color: entry.inf && entry.inf.glyphColor ? entry.inf.glyphColor : "#ffffff" }
                        }
                        Rectangle {
                            visible: !!entry.inf && !entry.inf.module && !entry.inf.art
                            anchors.fill: parent
                            radius: 8
                            color: "transparent"
                            border.width: Theme.hairline
                            border.color: Theme.edge
                            Icon { anchors.centerIn: parent; name: root.items === "extensions" ? "puzzle" : "app-window"; size: 15; color: Theme.fgDim }
                        }
                    }
                    Column {
                        id: texts
                        visible: !root.shortcuts
                        x: root.picker ? art.x + art.width + Theme.s3 : grip.visible ? grip.x + grip.width + Theme.s2 : 0
                        anchors.verticalCenter: parent.verticalCenter
                        width: (chips.visible ? chips.x - Theme.s3 : buttons.x) - x - Theme.s2
                        spacing: 1
                        Label {
                            width: parent.width
                            text: entry.name
                            wrapMode: Text.NoWrap
                            elide: Text.ElideMiddle
                            Accessible.ignored: true
                        }
                        Label {
                            width: parent.width
                            visible: text !== ""
                            text: entry.caption
                            role: "caption"
                            dim: true
                            wrapMode: Text.NoWrap
                            elide: Text.ElideRight
                            Accessible.ignored: true
                        }
                    }
                    Row {
                        visible: root.shortcuts
                        x: grip.visible ? grip.x + grip.width + Theme.s2 : 0
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.s1
                        Repeater {
                            model: root.shortcuts ? Store.accelKeys(entry.modelData) : []
                            Keycap { required property string modelData; text: modelData }
                        }
                    }
                    Row {   // colour presets: their main colours, as small chips
                        id: chips
                        visible: !!entry.inf && !!entry.inf.swatches
                        anchors.right: buttons.left
                        anchors.rightMargin: Theme.s3
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: -4
                        Repeater {
                            model: chips.visible ? entry.inf.swatches : []
                            Rectangle {
                                required property var modelData
                                width: 18; height: 18; radius: 9
                                color: modelData
                                border.width: Math.max(1, Theme.hairline)
                                border.color: Theme.card
                                Rectangle { anchors.fill: parent; radius: 9; color: "transparent"; border.width: Theme.hairline; border.color: Theme.edge }
                            }
                        }
                    }
                    Row {
                        id: buttons
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        IconButton {
                            visible: root.ordered
                            width: 28; height: 28
                            iconName: "arrow-up"
                            iconSize: 15
                            focusPolicy: Qt.NoFocus
                            enabled: entry.index > 0
                            text: qsTr("Move %1 up").arg(entry.name)
                            onClicked: root.move(entry.index, -1)
                        }
                        IconButton {
                            visible: root.ordered
                            width: 28; height: 28
                            iconName: "arrow-down"
                            iconSize: 15
                            focusPolicy: Qt.NoFocus
                            enabled: entry.index < root.values.length - 1
                            text: qsTr("Move %1 down").arg(entry.name)
                            onClicked: root.move(entry.index, 1)
                        }
                        IconButton {
                            width: 28; height: 28
                            iconName: "x"
                            iconSize: 14
                            focusPolicy: Qt.NoFocus
                            text: qsTr("Remove %1").arg(entry.name)
                            onClicked: root.removeAt(entry.index)
                        }
                    }
                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: Theme.hairline
                        color: Theme.divider
                        visible: !entry.selected && !(list.activeFocus && root.cur === entry.index + 1)
                    }
                }
            }
        }
        Rectangle {   // where a dragged row will land: a slot in the gap the other rows leave
            visible: root.dropTo >= 0
            x: -Theme.s2
            y: root.dropTo * (rows.height / Math.max(1, root.values.length)) + 3
            z: -1
            width: parent.width + 2 * Theme.s2
            height: rows.height / Math.max(1, root.values.length) - 6
            radius: Theme.radiusControl
            color: Theme.alpha(Theme.accentControl, 0.08)
            border.width: Math.max(1.5, Theme.hairline)
            border.color: Theme.accentControl
        }
    }

    // ---- adding: a menu of known ids, a key recorder, or a text field ---------------------------
    Item {
        id: addArea
        width: root.width
        height: Theme.controlHeight + 12

        Button {   // ids: pick from what the computer knows that isn't in the list yet
            id: pick
            objectName: root.objectName !== "" ? root.objectName + "-add" : ""
            property bool byKeys: false          // opened with Space or Enter, not the pointer
            property bool keyDown: false
            visible: root.picker && root.canAdd && root.choices.length > 0
            kind: "plain"
            x: -Theme.s2
            anchors.verticalCenter: parent.verticalCenter
            text: root.addLabel
            iconName: "plus"
            Accessible.role: Accessible.ButtonMenu
            Accessible.description: root.placeOn(pick)
            Keys.onPressed: function(e) {
                if (e.key === Qt.Key_Space || e.key === Qt.Key_Return || e.key === Qt.Key_Enter) keyDown = true
                e.accepted = false
            }
            onClicked: { byKeys = keyDown; keyDown = false; menu.open() }

            T.Menu {
                id: menu
                title: root.addLabel
                // Screen readers name the open menu after the button (a Menu can't take Accessible).
                Component.onCompleted: if (contentItem && contentItem.parent) contentItem.parent.Accessible.name = Qt.binding(function() { return root.addLabel })
                x: Theme.s2 - 6
                implicitWidth: Math.min(Math.max(280, root.width * 0.55), 380)
                implicitHeight: Math.min(contentItem.implicitHeight + topPadding + bottomPadding, 420)
                padding: 6
                leftMargin: Theme.popupInsets.x
                topMargin: Theme.popupInsets.y
                rightMargin: Theme.popupInsets.width
                bottomMargin: Theme.popupInsets.height
                transformOrigin: y < 0 ? Item.Bottom : Item.Top
                onAboutToShow: y = Theme.dropY(pick, implicitHeight, 4, pick.Window.height)
                // Opened with the keyboard: start on the first entry (after Qt restores the menu's
                // own focus, which would otherwise land on its list).
                onOpened: if (pick.byKeys) Qt.callLater(function() {
                    menu.currentIndex = -1
                    menu.currentIndex = 0
                    var first = menu.itemAt(0)
                    if (first) first.forceActiveFocus(Qt.TabFocusReason)
                })
                // Escape: back to the button (Qt gives focus to the window as a popup closes).
                onClosed: Qt.callLater(function() {
                    if (pick.byKeys && !list.activeFocus && pick.visible) pick.forceActiveFocus(Qt.TabFocusReason)
                })
                enter: Transition {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast }
                    NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.96; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
                }
                exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
                contentItem: ListView {
                    implicitHeight: contentHeight
                    model: menu.contentModel
                    interactive: contentHeight > height
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    currentIndex: menu.currentIndex
                    T.ScrollBar.vertical: ScrollBar {}
                }
                background: Rectangle {
                    radius: Theme.radiusCard
                    color: Theme.floating
                    border.width: Theme.hairline
                    border.color: Theme.glassEdge
                    Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 10; rightMargin: 10; topMargin: Theme.hairline } height: Theme.hairline; color: Theme.rim; opacity: 0.6 }
                }
                Instantiator {
                    model: root.choices
                    delegate: T.MenuItem {
                        id: mi
                        required property var modelData
                        readonly property var inf: root.info(modelData)
                        text: inf.title
                        implicitWidth: 260
                        implicitHeight: Theme.controlHeight + 6
                        leftPadding: Theme.s2
                        rightPadding: Theme.s3
                        hoverEnabled: true
                        Accessible.role: Accessible.MenuItem
                        Accessible.name: inf.caption !== "" ? inf.title + ", " + inf.caption : inf.title
                        onTriggered: Qt.callLater(root.picked, modelData)
                        contentItem: Item {
                            Item {
                                id: miArt
                                width: 22; height: 22
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property bool app: !mi.inf.module && !!mi.inf.iconName
                                ModuleIcon { visible: !!mi.inf.module; module: mi.inf.module; size: 22 }
                                AppIcon {
                                    visible: miArt.app
                                    anchors.fill: parent
                                    size: 22
                                    iconName: miArt.app ? mi.inf.iconName : ""
                                    standIn: miArt.app ? mi.inf.art : null
                                    symbolicScale: 0.75
                                    tintColor: Theme.fg
                                }
                                Rectangle {
                                    visible: !mi.inf.module && !!mi.inf.art && !miArt.app
                                    anchors.fill: parent
                                    radius: 6
                                    color: visible ? mi.inf.art[0] : "transparent"
                                    Icon { anchors.centerIn: parent; name: parent.visible ? mi.inf.art[1] : ""; size: 13; weight: 2.2; color: "#ffffff" }
                                }
                            }
                            Text {
                                x: miArt.width + Theme.s2
                                width: parent.width - x - miCaption.width - Theme.s2
                                anchors.verticalCenter: parent.verticalCenter
                                text: mi.inf.title
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.bodySize
                                color: Theme.fg
                            }
                            Text {
                                id: miCaption
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                text: mi.inf.caption
                                textFormat: Text.PlainText
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.captionSize
                                color: Theme.fgDim
                            }
                        }
                        background: Rectangle {
                            radius: Theme.radiusControl - 2
                            color: mi.highlighted ? Theme.hover : "transparent"
                        }
                    }
                    onObjectAdded: function(index, object) { menu.insertItem(index, object) }
                    onObjectRemoved: function(index, object) { menu.removeItem(object) }
                }
            }
        }
        Label {    // ids, nothing left to add
            visible: root.picker && root.canAdd && root.choices.length === 0
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, parent.width - (hint.visible ? hint.width + Theme.s4 : 0))
            text: root.noneLeft
            role: "caption"
            dim: true
            elide: Text.ElideRight
            wrapMode: Text.NoWrap
        }

        T.TextField {   // typed text
            id: field
            visible: !root.shortcuts && !root.picker
            anchors.left: parent.left
            anchors.right: addButton.left
            anchors.rightMargin: Theme.s2
            anchors.verticalCenter: parent.verticalCenter
            height: Theme.controlHeight
            leftPadding: Theme.s3
            placeholderTextColor: Theme.fgDim
            Placeholder { hint: root.addLabel }
            color: Theme.fg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.bodySize
            verticalAlignment: TextInput.AlignVCenter
            Accessible.name: root.addLabel
            placeholderText: root.placeOn(field)     // its description (see Field.description)
            onAccepted: addButton.clicked()
            background: Rectangle {
                radius: Theme.radiusControl
                color: Theme.card
                border.width: field.activeFocus ? 2 : Theme.hairline
                border.color: field.activeFocus ? Theme.focusRing : Theme.controlEdge
            }
        }
        T.Control {   // shortcuts: listens for the next key combination
            id: recorder
            visible: root.shortcuts && root.recording
            anchors.left: parent.left
            anchors.right: addButton.left
            anchors.rightMargin: Theme.s2
            anchors.verticalCenter: parent.verticalCenter
            height: Theme.controlHeight
            focusPolicy: Qt.StrongFocus
            Accessible.role: Accessible.EditableText
            Accessible.name: qsTr("Press the new shortcut. Escape cancels.")
            onVisibleChanged: if (visible) forceActiveFocus()
            onActiveFocusChanged: if (!activeFocus) root.recording = false
            // Every key is the recorder's while it listens, the window's own shortcuts (Ctrl+W) too.
            Keys.onShortcutOverride: function(e) { e.accepted = true }
            // The key as GTK names it in a shortcut, from the key itself: the text a key types is
            // no use here (Ctrl+V types a control character, Super+Space types a space).
            function keyName(k) {
                if (k >= Qt.Key_A && k <= Qt.Key_Z) return String.fromCharCode(k + 32)
                if (k >= Qt.Key_0 && k <= Qt.Key_9) return String.fromCharCode(k)
                if (k >= Qt.Key_F1 && k <= Qt.Key_F35) return "F" + (k - Qt.Key_F1 + 1)
                var named = {}
                named[Qt.Key_Space] = "space"; named[Qt.Key_Return] = "Return"; named[Qt.Key_Enter] = "Return"
                named[Qt.Key_Tab] = "Tab"; named[Qt.Key_Backspace] = "BackSpace"; named[Qt.Key_Delete] = "Delete"
                named[Qt.Key_Insert] = "Insert"; named[Qt.Key_Home] = "Home"; named[Qt.Key_End] = "End"
                named[Qt.Key_PageUp] = "Page_Up"; named[Qt.Key_PageDown] = "Page_Down"; named[Qt.Key_Print] = "Print"
                named[Qt.Key_Left] = "Left"; named[Qt.Key_Right] = "Right"; named[Qt.Key_Up] = "Up"; named[Qt.Key_Down] = "Down"
                named[Qt.Key_Period] = "period"; named[Qt.Key_Comma] = "comma"; named[Qt.Key_Slash] = "slash"
                named[Qt.Key_Backslash] = "backslash"; named[Qt.Key_Minus] = "minus"; named[Qt.Key_Equal] = "equal"
                named[Qt.Key_Semicolon] = "semicolon"; named[Qt.Key_Apostrophe] = "apostrophe"; named[Qt.Key_QuoteLeft] = "grave"
                named[Qt.Key_BracketLeft] = "bracketleft"; named[Qt.Key_BracketRight] = "bracketright"
                return named[k] || ""
            }
            Keys.onPressed: function(e) {
                e.accepted = true
                if (e.key === Qt.Key_Escape) { root.recording = false; addShortcut.forceActiveFocus(Qt.TabFocusReason); return }
                var mods = [Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_Super_L, Qt.Key_Super_R]
                if (mods.indexOf(e.key) >= 0) return
                var a = ""
                if (e.modifiers & Qt.MetaModifier) a += "<Super>"
                if (e.modifiers & Qt.ControlModifier) a += "<Control>"
                if (e.modifiers & Qt.AltModifier) a += "<Alt>"
                if (e.modifiers & Qt.ShiftModifier) a += "<Shift>"
                var k = keyName(e.key)
                if (k === "" || a === "") return          // a shortcut needs a modifier and a key
                root.add(a + k)
                root.recording = false
                addShortcut.forceActiveFocus(Qt.TabFocusReason)
            }
            background: Rectangle {
                radius: Theme.radiusControl
                color: Theme.selectionWash
                border.width: 2
                border.color: Theme.focusRing
            }
            contentItem: Label {
                leftPadding: Theme.s3
                verticalAlignment: Text.AlignVCenter
                text: qsTr("Press the new shortcut…")
                color: Theme.accentText
            }
        }
        Button {   // shortcuts: a quiet "Add shortcut" under the keys, where the next one would go
            id: addShortcut
            visible: root.shortcuts && !root.recording
            kind: "plain"
            x: -Theme.s2
            anchors.verticalCenter: parent.verticalCenter
            text: root.addLabel
            iconName: "plus"
            Accessible.name: qsTr("Add a shortcut: %1").arg(root.accessibleName)   // two on a page: named by their setting
            Accessible.description: root.placeOn(addShortcut)
            onClicked: root.recording = true
        }
        Button {
            id: addButton
            visible: (!root.shortcuts && !root.picker) || root.recording
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: root.recording ? qsTr("Cancel") : qsTr("Add")
            iconName: root.recording ? "" : "plus"
            enabled: root.shortcuts || field.text.trim().length > 0
            Accessible.description: root.recording ? ""
                : root.placeAtEnd && root.lastStop === addButton && root.listPlace !== "" ? root.addLabel + ". " + root.listPlace
                : root.addLabel
            onClicked: {
                if (root.shortcuts) { root.recording = false; return }
                root.add(field.text.trim())
                field.text = ""
            }
        }

        // While the rows have keyboard focus: the keys that act on the selected one.
        Row {
            id: hint
            readonly property bool fits: root.width >= width + (pick.visible ? pick.width : addShortcut.visible ? addShortcut.width : 0) + Theme.s4
            visible: list.activeFocus && root.keyboard && (root.picker || root.shortcuts) && fits
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.s1
            Accessible.ignored: true
            Keycap { text: qsTr("Delete"); anchors.verticalCenter: parent.verticalCenter }
            Label { text: qsTr("removes"); role: "caption"; dim: true; rightPadding: Theme.s3; anchors.verticalCenter: parent.verticalCenter }
            Keycap { visible: root.ordered; text: qsTr("Alt"); anchors.verticalCenter: parent.verticalCenter }
            Keycap { visible: root.ordered; text: "↑"; anchors.verticalCenter: parent.verticalCenter }
            Keycap { visible: root.ordered; text: "↓"; anchors.verticalCenter: parent.verticalCenter }
            Label { visible: root.ordered; text: qsTr("moves"); role: "caption"; dim: true; anchors.verticalCenter: parent.verticalCenter }
        }
    }
}
