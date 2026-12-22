import QtQuick
import QtQuick.Templates as T

// "On this page": the groups of a long page, as chips. Pick one to go there; the one in view is
// marked. One stop for Tab, with the arrow keys moving inside it.
Column {
    id: ix
    property Item page: null                // a Page (goToGroup, groupAt)
    property var groups: []                 // [{ title, count, module? }]
    readonly property int count: groups.length
    // Named here too: groupAt maps positions, which a binding doesn't follow by itself.
    readonly property int current: page && visible ? (page.contentY, page.contentHeight, page.groupAt(count)) : 0
    spacing: Theme.s2
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("On this page")
    function move(from, by) {
        var to = chips.itemAt(Math.max(0, Math.min(count - 1, from + by)))
        if (to) to.forceActiveFocus(Qt.TabFocusReason)
    }
    Label { text: qsTr("On this page"); role: "caption"; dim: true; leftPadding: Theme.s1; Accessible.ignored: true }
    Flow {
        width: parent.width
        spacing: Theme.s2
        Repeater {
            id: chips
            model: ix.groups
            T.AbstractButton {
                id: chip
                required property var modelData
                required property int index
                readonly property bool here: index === ix.current
                objectName: "index-" + index
                implicitWidth: line.implicitWidth + 2 * Theme.s3
                implicitHeight: Math.max(32, line.implicitHeight + 2 * Theme.s2)
                hoverEnabled: true
                focusPolicy: here || activeFocus ? Qt.StrongFocus : Qt.ClickFocus
                Accessible.role: Accessible.Link
                Accessible.selectable: true
                Accessible.selected: here
                Accessible.name: modelData.title
                Accessible.description: Store.plural(qsTr("%n setting(s)", "", modelData.count), modelData.count)
                onClicked: ix.page.goToGroup(index, visualFocus)
                Keys.onTabPressed: function(e) { e.accepted = ix.page.tabFromIndex(ix.current) }
                Keys.onLeftPressed: ix.move(index, -1)
                Keys.onUpPressed: ix.move(index, -1)
                Keys.onRightPressed: ix.move(index, 1)
                Keys.onDownPressed: ix.move(index, 1)
                contentItem: Item {
                    Row {
                        id: line
                        anchors.centerIn: parent
                        spacing: Theme.s2
                        ModuleIcon {
                            visible: !!chip.modelData.module
                            module: chip.modelData.module || null
                            size: 18
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Label { text: chip.modelData.title; wrapMode: Text.NoWrap; anchors.verticalCenter: parent.verticalCenter }
                        Label { text: chip.modelData.count; role: "caption"; dim: true; tabular: true; wrapMode: Text.NoWrap; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
                background: Rectangle {
                    radius: height / 2
                    color: chip.here ? Theme.selectedRow : chip.down ? Theme.pressed : chip.hovered ? Theme.hover : "transparent"
                    border.width: chip.here && Theme.highContrast ? 2 : Theme.hairline
                    border.color: Theme.edge
                }
                FocusRing { target: chip; controlRadius: chip.height / 2 }
            }
        }
    }
}
