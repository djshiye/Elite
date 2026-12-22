import QtQuick
import QtQuick.Templates as T

// A list of choices behind a button. The list floats on a solid surface (nothing is
// blurred behind things inside the window) with the glass edge, rim light and shadow.
T.ComboBox {
    id: control
    property var choices: []          // [[value, label], ...]
    property var current
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said after the rest
    property bool atEnd: false            // it sits at the end of its row: a wider list ends where it does
    signal picked(var value)
    model: choices
    textRole: ""
    currentIndex: {
        for (var i = 0; i < choices.length; i++) if (choices[i][0] === current) return i
        return -1
    }
    displayText: currentIndex >= 0 ? choices[currentIndex][1] : ""
    implicitHeight: Theme.controlHeight
    implicitWidth: Math.max(140, labelMetrics.advanceWidth + 56)
    leftPadding: Theme.s3
    rightPadding: 32
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.ComboBox
    Accessible.name: accessibleName
    Accessible.description: listPlace === "" ? displayText : displayText === "" ? listPlace : displayText + ". " + listPlace
    onActivated: function(i) { current = choices[i][0]; picked(current) }
    // Focus stays on the box while its list is open (Qt Quick's ComboBox reads the keys there), so a
    // screen reader hears no focus move: say the highlighted entry as the list opens and as it moves,
    // and the box's choice when the list closes ("Inherit, current, 1 of 5"; "Title weight, Bold").
    function entryWords(i) {
        if (i < 0 || i >= choices.length) return ""
        return choices[i][1] + (i === currentIndex ? ", " + qsTr("current") : "") + ", "
               + qsTr("%1 of %2").arg(i + 1).arg(choices.length)
    }
    property string lastSaid: ""          // what was last said (the tests read it)
    function say(text) { if (text !== "") { lastSaid = text; Accessible.announce(text, Accessible.Assertive) } }
    onHighlightedIndexChanged: if (popup.opened) say(entryWords(highlightedIndex))
    TextMetrics { id: labelMetrics; font: control.font; text: control.displayText }
    // The list is as wide as its longest entry, whatever the box shows now.
    FontMetrics { id: entryMetrics; font: control.font }
    function listWidth() {
        var w = 0
        for (var i = 0; i < choices.length; i++) w = Math.max(w, entryMetrics.advanceWidth(choices[i][1]))
        return Math.min(480 * Math.max(1, Theme.textScale), Math.ceil(w) + 60)       // its mark, gaps and edges
    }

    contentItem: Text {
        text: control.displayText
        textFormat: Text.PlainText
        font: control.font
        color: control.enabled ? Theme.fg : Theme.fgDisabled
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Icon {
        x: control.width - width - 10
        anchors.verticalCenter: parent.verticalCenter
        name: "chevron-down"
        size: 14
        weight: 2.2
        color: Theme.fgDim
        rotation: control.popup.visible ? 180 : 0
        Behavior on rotation { NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: control.down ? Theme.cardHover : Theme.card
        border.width: Theme.hairline
        border.color: Theme.controlEdge
        Rectangle { anchors.fill: parent; radius: parent.radius; color: Theme.hover; visible: control.hovered }
    }
    delegate: T.ItemDelegate {
        id: item
        required property var modelData
        required property int index
        width: ListView.view.width
        height: Theme.controlHeight
        text: modelData[1]
        highlighted: control.highlightedIndex === index
        hoverEnabled: true
        Accessible.role: Accessible.MenuItem
        Accessible.name: text
        Accessible.checked: index === control.currentIndex
        contentItem: Row {
            spacing: Theme.s2
            leftPadding: Theme.s2
            Item {
                width: 16; height: parent.height
                Icon { anchors.centerIn: parent; name: "check"; size: 14; weight: 2.4; color: Theme.accentText; visible: item.index === control.currentIndex }
            }
            Text {
                text: item.text
                textFormat: Text.PlainText
                width: item.width - x - Theme.s3
                elide: Text.ElideRight
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                color: Theme.fg
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        background: Rectangle {
            radius: Theme.radiusControl - 2
            color: item.highlighted ? Theme.hover : "transparent"
        }
    }
    popup: T.Popup {
        id: pop
        property real entries: 0
        width: Math.max(control.width, 200, entries)
        x: control.atEnd ? control.width - width : 0
        implicitHeight: Math.min(contentItem.implicitHeight + 12, 320)
        padding: 6
        leftMargin: Theme.popupInsets.x
        topMargin: Theme.popupInsets.y
        rightMargin: Theme.popupInsets.width
        bottomMargin: Theme.popupInsets.height
        onAboutToShow: { entries = control.listWidth(); y = Theme.dropY(control, implicitHeight, 6, control.Window.height) }
        onOpened: control.say(control.entryWords(control.highlightedIndex))
        onClosed: control.say(control.accessibleName + (control.displayText !== "" ? ", " + control.displayText : ""))
        transformOrigin: Item.Top
        enter: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast }
            NumberAnimation { property: "scale"; from: Theme.reduceMotion ? 1 : 0.96; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
        }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
            T.ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle {
            radius: Theme.radiusCard
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
            Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 10; rightMargin: 10; topMargin: Theme.hairline } height: Theme.hairline; color: Theme.rim; opacity: 0.6 }
        }
    }
    FocusRing { target: control; controlRadius: Theme.radiusControl }
}
