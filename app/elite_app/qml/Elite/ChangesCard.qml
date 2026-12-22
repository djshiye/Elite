import QtQuick

// What a setup changes, module by module, before anything is written: the settings it sets, the ones that go back to
// Elite's defaults, and on or off. modules: [{id, name, set, reset, turn}] (Store.changeLines says each in words).
Card {
    id: card
    property var modules: []
    visible: modules.length > 0
    width: parent.width
    height: list.height
    Column {
        id: list
        width: parent.width
        Repeater {
            model: card.modules
            Item {
                id: r
                required property var modelData
                required property int index
                width: list.width
                height: Math.max(56, texts.implicitHeight + 2 * Theme.s3)
                Accessible.role: Accessible.ListItem
                Accessible.name: modelData.name + ". " + what.lines.join(". ")
                ModuleIcon {
                    id: ri
                    x: Theme.s4
                    anchors.verticalCenter: parent.verticalCenter
                    module: Store.module(r.modelData.id)
                    size: 28
                }
                Column {
                    id: texts
                    anchors.left: ri.right
                    anchors.leftMargin: Theme.s3
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.s4
                    anchors.verticalCenter: parent.verticalCenter
                    Label { text: r.modelData.name; width: parent.width }
                    Repeater {
                        id: what
                        readonly property var lines: Store.changeLines(r.modelData)
                        model: lines
                        Label {
                            required property string modelData
                            width: texts.width
                            role: "caption"
                            dim: true
                            text: modelData
                            Accessible.ignored: true
                        }
                    }
                }
                Rectangle {
                    visible: r.index < card.modules.length - 1
                    anchors.bottom: parent.bottom
                    x: Theme.s4 + 28 + Theme.s3
                    width: parent.width - x
                    height: Theme.hairline
                    color: Theme.divider
                }
            }
        }
    }
}
