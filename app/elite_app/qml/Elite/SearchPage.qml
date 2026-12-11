import QtQuick

// Search across every module: results grouped by module, each a working setting, with the
// group it lives in. Nothing found says so and suggests the next step.
Page {
    id: sp
    property string query: ""
    readonly property var results: Store.search(query)
    readonly property int total: { var n = 0; for (var i = 0; i < results.length; i++) n += results[i].hits.length; return n }
    title: qsTr("Search")
    subtitle: total ? Store.plural(qsTr("%n setting(s) for “%1”", "", total), total).arg(query) : ""
    toolbarTitle: qsTr("Search")

    // The count, said once typing pauses (a status message: focus stays in the search field).
    readonly property string countWords: total ? Store.plural(qsTr("%n setting(s) found", "", total), total)
                                               : qsTr("No settings match “%1”").arg(query)
    onCountWordsChanged: if (query !== "") sayCount.restart()
    Component.onCompleted: if (query !== "") sayCount.restart()
    Timer {
        id: sayCount
        interval: 700
        onTriggered: sp.focusHeading.Accessible.announce(sp.countWords)
    }

    Column {
        visible: sp.total === 0
        width: parent.width
        topPadding: Theme.s10
        spacing: Theme.s2
        Rectangle {
            width: 64; height: 64; radius: 32
            anchors.horizontalCenter: parent.horizontalCenter
            color: Theme.softWash
            Icon { anchors.centerIn: parent; name: "search"; size: 26; color: Theme.fgDim }
        }
        Item { width: 1; height: Theme.s2 }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            role: "headline"
            text: qsTr("No settings match “%1”").arg(sp.query)
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            dim: true
            text: Theme.tidy(qsTr("Try another word, like “panel” or “glass”, or pick a module on the left."))
        }
    }

    Repeater {
        model: sp.results
        Column {
            id: group
            required property var modelData
            width: parent.width
            spacing: Theme.s2
            Row {
                spacing: Theme.s2
                leftPadding: Theme.s1
                ModuleIcon { module: group.modelData.module; size: 20; anchors.verticalCenter: parent.verticalCenter }
                Label {
                    text: group.modelData.module.name
                    strong: true
                    anchors.verticalCenter: parent.verticalCenter
                    Accessible.role: Accessible.Heading
                }
                Label {
                    text: Store.plural(qsTr("%n result(s)", "", group.modelData.hits.length), group.modelData.hits.length)
                    role: "caption"; dim: true
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
            Card {
                width: parent.width
                height: hitCol.height
                Column {
                    id: hitCol
                    width: parent.width
                    Repeater {
                        model: group.modelData.hits
                        SettingRow {
                            required property var modelData
                            required property int index
                            moduleId: group.modelData.module.id
                            spec: modelData.spec
                            context: modelData.section
                            last: index === group.modelData.hits.length - 1
                        }
                    }
                }
            }
        }
    }
}
