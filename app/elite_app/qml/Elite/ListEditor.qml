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
    property bool shortcuts: false
    property string items: ""                // id lists: "trayicons-known", "extensions" or "apps"
    property bool ordered: false
    property bool recording: false
    property string addLabel: shortcuts ? qsTr("Add shortcut")
                                        : qsTr("Add to %1").arg(accessibleName.toLowerCase())
    readonly property bool picker: items !== ""
    readonly property int rev: Store.revision
    readonly property var choices: { rev; return picker ? Store.itemChoices(items, values) : [] }
    readonly property string noneLeft: items === "trayicons-known" ? qsTr("Every icon Tray Icons has seen is in this list.")
                                     : items === "extensions" ? qsTr("Every installed extension is in this list.")
                                     : qsTr("Every installed app is in this list.")
    property int cur: 0                      // the selected row
    property bool keyboard: false            // the selection shows the focus ring only when reached by keys
    signal changed(var values)
    spacing: 0

    function commit(v) { values = v; changed(v) }
    function add(v) {
        if (!v || values.indexOf(v) >= 0) return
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
        var l = values.slice(), t = l[i]; l[i] = l[j]; l[j] = t
        cur = j
        commit(l)
    }
    function picked(v) {
        add(v)
        cur = Math.max(0, values.indexOf(v))
        list.pointer = !pick.byKeys
        list.forceActiveFocus(Qt.OtherFocusReason)
    }
    function focusAdd() {
        var f = picker ? (choices.length > 0 ? pick : null) : shortcuts ? addShortcut : field
        if (f) f.forceActiveFocus(Qt.TabFocusReason)
    }
    function info(v) { return picker ? Store.itemInfo(items, v) : null }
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
        Accessible.name: root.accessibleName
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
                    Accessible.role: Accessible.ListItem
                    Accessible.name: caption !== "" ? name + ", " + caption : name
                    Accessible.description: root.ordered ? qsTr("%1 of %2").arg(index + 1).arg(root.values.length) : ""
                    Accessible.focusable: true
                    Accessible.selected: selected

                    Rectangle {   // selected: a wash, plus the focus ring when reached by keys
                        id: wash
                        x: -Theme.s2
                        y: 2
                        width: parent.width + 2 * Theme.s2
                        height: parent.height - 4
                        radius: Theme.radiusControl
                        color: Theme.selectionWash
                        visible: entry.selected
                    }
                    FocusRing { target: wash; shown: entry.selected && root.keyboard }
                    MouseArea {
                        anchors.fill: parent
                        onPressed: {
                            root.cur = entry.index
                            if (list.activeFocus) { root.keyboard = false; return }
                            list.pointer = true
                            list.forceActiveFocus(Qt.MouseFocusReason)
                        }
                    }

                    Item {   // the icon of an id: its module's tile, the app's icon, or an outline
                        id: art
                        visible: root.picker
                        width: root.picker ? 28 : 0
                        height: 28
                        anchors.verticalCenter: parent.verticalCenter
                        ModuleIcon {
                            visible: !!entry.inf && !!entry.inf.module
                            module: entry.inf ? entry.inf.module : null
                            size: 28
                        }
                        Rectangle {
                            visible: !!entry.inf && !entry.inf.module && !!entry.inf.art
                            anchors.fill: parent
                            radius: 8
                            color: visible ? entry.inf.art[0] : "transparent"
                            Icon { anchors.centerIn: parent; name: parent.visible ? entry.inf.art[1] : ""; size: 16; weight: 2.2; color: "#ffffff" }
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
                        x: root.picker ? art.width + Theme.s3 : 0
                        anchors.verticalCenter: parent.verticalCenter
                        width: buttons.x - x - Theme.s2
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
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.s1
                        Repeater {
                            model: root.shortcuts ? Store.accelKeys(entry.modelData) : []
                            Keycap { required property string modelData; text: modelData }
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
            visible: root.picker && root.choices.length > 0
            kind: "plain"
            x: -Theme.s2
            anchors.verticalCenter: parent.verticalCenter
            text: root.addLabel
            iconName: "plus"
            Accessible.role: Accessible.ButtonMenu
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
                        readonly property var inf: Store.itemInfo(root.items, modelData)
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
                                ModuleIcon { visible: !!mi.inf.module; module: mi.inf.module; size: 22 }
                                Rectangle {
                                    visible: !mi.inf.module && !!mi.inf.art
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
            visible: root.picker && root.choices.length === 0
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
            placeholderText: root.addLabel
            placeholderTextColor: Theme.fgDim
            Placeholder {}
            color: Theme.fg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.bodySize
            verticalAlignment: TextInput.AlignVCenter
            Accessible.name: root.addLabel
            onAccepted: addButton.clicked()
            background: Rectangle {
                radius: Theme.radiusControl
                color: Theme.card
                border.width: field.activeFocus ? 2 : Theme.hairline
                border.color: field.activeFocus ? Theme.focusRing : Theme.edge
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
                var k = e.text && e.text.trim() !== "" ? e.text.toLowerCase() : ""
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
            Accessible.description: root.recording ? "" : root.addLabel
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
