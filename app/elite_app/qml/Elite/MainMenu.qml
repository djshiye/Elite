import QtQuick
import QtQuick.Templates as T

// The main menu, at the end of the toolbar before the window buttons (GNOME's primary menu).
// Three groups: upkeep (Check for updates, Check and repair, and Extensions you already had when Elite took some over),
// your setup (Save your setup, Load a setup, Keep your computers the same, Restore points) and help (Keyboard shortcuts,
// About Elite). F10 opens it, as in every GNOME app. Arrow keys move, Return picks, Escape closes and focus goes back to the button. What was picked goes out through picked();
// App does it, so a sheet opened from here gives focus back to this button.
IconButton {
    id: button
    objectName: "mainMenuButton"
    iconName: "menu"
    text: qsTr("Main menu")
    tip: text
    Accessible.role: Accessible.ButtonMenu
    signal picked(string what, bool byKeys)
    property bool byKeys: false              // opened with the keyboard: start on the first item, ring on the way back
    property bool keyDown: false
    readonly property alias opened: menu.visible
    readonly property bool hasTakeover: { Store.revision; return Store.takeover.length > 0 }
    readonly property bool busy: Store.updatePhase === "checking" || Store.updatePhase === "installing"

    Keys.onPressed: function(e) {
        if (e.key === Qt.Key_Space || e.key === Qt.Key_Return || e.key === Qt.Key_Enter) keyDown = true
        e.accepted = false
    }
    onClicked: { toggle(keyDown); keyDown = false }
    function toggle(keys) {
        if (menu.visible) { menu.close(); return }
        byKeys = keys
        menu.open()
    }
    function pick(what) {
        var k = byKeys
        Qt.callLater(function() { button.picked(what, k) })
    }

    T.Menu {
        id: menu
        objectName: "mainMenu"
        title: button.text
        // Screen readers name the open menu after the button (a Menu can't take Accessible).
        Component.onCompleted: if (contentItem && contentItem.parent) {
            contentItem.parent.Accessible.name = Qt.binding(function() { return button.text })
            contentItem.parent.Accessible.role = Accessible.PopupMenu
        }
        x: button.width - width + 6                 // its right edge lines up with the button's
        y: button.height + 6
        implicitWidth: Math.max(244, contentItem.implicitWidth + leftPadding + rightPadding)
        implicitHeight: contentItem.implicitHeight + topPadding + bottomPadding
        padding: 6
        leftMargin: Theme.popupInsets.x
        topMargin: Theme.popupInsets.y
        rightMargin: Theme.popupInsets.width
        bottomMargin: Theme.popupInsets.height
        transformOrigin: Item.TopRight
        // Opened with the keyboard: start on the first item that can be picked.
        onOpened: if (button.byKeys) Qt.callLater(function() {
            for (var i = 0; i < menu.count; i++) {
                var it = menu.itemAt(i)
                if (it && it.enabled && it.activeFocusOnTab !== false && it.height > 0) {
                    // The menu has already put focus on it quietly; take it off first so this is a
                    // real move from the keyboard, which draws the ring.
                    menu.contentItem.forceActiveFocus()
                    it.forceActiveFocus(Qt.TabFocusReason)
                    return
                }
            }
        })
        // Back to the button (Qt gives focus to the window as a popup closes), unless a sheet the
        // menu opened has it now: that sheet gives it back to the button when it closes.
        onClosed: Qt.callLater(function() {
            if (button.byKeys && Store.sheets === 0 && button.visible) button.forceActiveFocus(Qt.TabFocusReason)
        })
        enter: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast }
            NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.96; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
        }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
        contentItem: ListView {
            implicitHeight: contentHeight
            implicitWidth: {
                var w = 0
                for (var i = 0; i < menu.count; i++) {
                    var it = menu.itemAt(i)
                    if (it) w = Math.max(w, it.implicitWidth)
                }
                return w
            }
            model: menu.contentModel
            interactive: false
            currentIndex: menu.currentIndex
        }
        background: Rectangle {
            radius: Theme.radiusCard
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
            Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 10; rightMargin: 10; topMargin: Theme.hairline } height: Theme.hairline; color: Theme.rim; opacity: 0.6 }
        }

        // Upkeep
        MenuEntry {
            objectName: "menu-updates"
            text: button.busy ? qsTr("Checking for updates…") : qsTr("Check for updates")
            enabled: !button.busy
            onTriggered: button.pick("updates")
        }
        MenuEntry {
            objectName: "menu-repair"
            text: qsTr("Check and repair…")
            visible: Store.repairAvailable
            enabled: Store.repairAvailable
            onTriggered: button.pick("repair")
        }
        MenuEntry {
            objectName: "menu-takeover"
            text: Store.takeoverInto !== "" ? qsTr("Extensions %1 replaced").arg(Store.takeoverInto) : qsTr("Extensions you already had")
            visible: button.hasTakeover
            enabled: button.hasTakeover               // the arrow keys skip it while it's hidden
            onTriggered: button.pick("takeover")
        }
        Divider {}
        // Your setup
        MenuEntry {
            objectName: "menu-save-setup"
            text: qsTr("Save your setup…")
            keys: qsTr("Ctrl+S")
            onTriggered: button.pick("save-setup")
        }
        MenuEntry {
            objectName: "menu-load-setup"
            text: qsTr("Load a setup…")
            keys: qsTr("Ctrl+O")
            onTriggered: button.pick("load-setup")
        }
        MenuEntry {
            objectName: "menu-same"
            text: qsTr("Keep your computers the same…")
            onTriggered: button.pick("same")
        }
        MenuEntry {
            objectName: "menu-restore"
            text: qsTr("Restore points…")
            onTriggered: button.pick("restore")
        }
        Divider {}
        // Help
        MenuEntry {
            objectName: "menu-shortcuts"
            text: qsTr("Keyboard shortcuts")
            keys: qsTr("Ctrl+?")
            onTriggered: button.pick("shortcuts")
        }
        MenuEntry {
            objectName: "menu-about"
            text: qsTr("About Elite")
            onTriggered: button.pick("about")
        }
    }

    component Divider: T.MenuSeparator {
        implicitWidth: 200
        implicitHeight: Theme.s3
        contentItem: Rectangle { implicitHeight: Theme.hairline; color: Theme.divider }
        topPadding: Math.floor((Theme.s3 - Theme.hairline) / 2)
        bottomPadding: topPadding
        leftPadding: Theme.s2
        rightPadding: Theme.s2
    }

    component MenuEntry: T.MenuItem {
        id: mi
        property string keys: ""                   // the item's shortcut, drawn at the right
        implicitWidth: leftPadding + label.implicitWidth + (keys !== "" ? Theme.s6 + hint.implicitWidth : 0) + rightPadding
        implicitHeight: visible ? Math.max(Theme.controlHeight + 2, Math.ceil(Theme.bodySize * 1.4) + Theme.s2) : 0
        height: implicitHeight
        leftPadding: Theme.s3
        rightPadding: Theme.s3
        hoverEnabled: true
        Accessible.role: Accessible.MenuItem
        Accessible.name: text
        Accessible.description: keys
        contentItem: Item {
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - (hint.visible ? hint.width + Theme.s4 : 0)
                text: mi.text
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                color: mi.enabled ? Theme.fg : Theme.fgDisabled
            }
            Text {
                id: hint
                visible: mi.keys !== ""
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: mi.keys
                textFormat: Text.PlainText
                font.family: Theme.fontFamily
                font.pixelSize: Theme.captionSize
                color: Theme.fgDim
            }
        }
        // The pointer's item gets the hover wash; the keyboard's also gets the focus ring, drawn
        // inside the item so the menu's edge never cuts it.
        background: Rectangle {
            radius: Theme.radiusControl - 2
            color: mi.highlighted && mi.enabled ? Theme.hover : "transparent"
            border.width: mi.visualFocus ? 2 : 0
            border.color: Theme.focusRing
        }
    }
}
