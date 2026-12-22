import QtQuick

// Something that needs you, at the top of the Overview. Its tone sets the glyph and the
// edge colour; the words carry the meaning, never the colour alone.
Card {
    id: card
    property string tone: "info"          // info, warning, danger, success
    property string iconName: tone === "danger" ? "circle-alert" : (tone === "warning" ? "triangle-alert" : "info")
    property var module: null             // show this module's icon instead of a glyph
    property url image: ""                // or a picture (the Elite app icon)
    property string title
    property string body
    property string detail: ""            // technical text, smaller; shown on request (Details)
    property bool detailShown: false
    // Opening Details says the error aloud too: Qt 6.10 has no expanded state to announce it.
    onDetailShownChanged: if (detailShown && detail !== "") card.Accessible.announce(detail)
    property string note: ""              // a line under the text, such as why something didn't work
    default property alias actions: actionRow.data
    // The card's first button that can take focus: where focus goes when the card before it closes.
    function firstAction() { return firstStop(actionRow) }
    function firstStop(item) {
        for (var i = 0; i < item.children.length; i++) {
            var c = item.children[i]
            if (!c.visible || !c.enabled) continue
            if (c.activeFocusOnTab) return c
            var d = firstStop(c)
            if (d) return d
        }
        return null
    }
    readonly property color toneColor: tone === "danger" ? Theme.danger : tone === "warning" ? Theme.warning
                                     : tone === "success" ? Theme.success : Theme.accentText
    width: parent ? parent.width : 600
    height: content.implicitHeight + 2 * Theme.s4
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.description: body

    Rectangle {   // a problem's tone, as a 3 px bar on the leading edge (news and offers have none)
        visible: card.tone === "danger" || card.tone === "warning"
        x: 0
        y: Theme.s3
        width: 3
        height: parent.height - 2 * Theme.s3
        radius: 1.5
        color: card.toneColor
    }
    Item {
        id: content
        x: Theme.s4 + 4
        y: Theme.s4
        width: parent.width - x - Theme.s4
        implicitHeight: Math.max(lead.height, textCol.implicitHeight) + (actionRow.children.length ? actionRow.height + Theme.s3 : 0)
        Item {
            id: lead
            width: 32
            height: 32
            ModuleIcon {
                visible: card.module !== null
                module: card.module
                size: 32
            }
            Image {
                visible: card.module === null && card.image != ""
                anchors.fill: parent
                source: card.image
                sourceSize: Qt.size(64, 64)
                smooth: true
            }
            Rectangle {
                visible: card.module === null && card.image == ""
                anchors.fill: parent
                radius: Theme.radiusControl
                color: Theme.statusWash(card.toneColor)
                Icon { anchors.centerIn: parent; name: card.iconName; size: 18; color: card.toneColor; weight: 2.2 }
            }
        }
        Column {
            id: textCol
            anchors.left: lead.right
            anchors.leftMargin: Theme.s3
            anchors.right: parent.right
            spacing: 2
            Label { text: card.title; strong: true; width: parent.width }
            Label { text: Theme.tidy(card.body); dim: true; width: parent.width; visible: text !== "" }
            Label { text: Theme.tidy(card.note); width: parent.width; visible: text !== ""; topPadding: 2 }
            Text {
                visible: card.detail !== "" && card.detailShown
                text: card.detail
                textFormat: Text.PlainText
                width: parent.width
                topPadding: 4
                wrapMode: Text.WrapAnywhere
                font.family: Theme.monoFamily
                font.pixelSize: Theme.captionSize
                color: Theme.fgDim
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
        Flow {
            id: actionRow
            anchors.left: textCol.left
            anchors.right: parent.right
            anchors.top: textCol.bottom
            anchors.topMargin: Theme.s3
            spacing: Theme.s2
        }
    }
}
