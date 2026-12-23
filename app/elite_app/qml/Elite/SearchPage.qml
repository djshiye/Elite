import QtQuick

// Search across every module: the modules with that name, each a way to its page, then the settings,
// grouped by module, each one working right here, with the group it lives in. Nothing found says so and
// suggests the next step.
// The results follow the typing once it pauses for a moment, never key by key, so typing costs
// nothing and a screen reader keeps up (review round 8). Rows that still match stay as they are,
// and only rows near the view are made (RowList).
Page {
    id: sp
    property string query: ""                // what is typed (App)
    property string shownQuery: ""           // what the results on screen are for
    readonly property int total: results.total
    property var shownModules: []            // the modules found by their name
    readonly property bool nothing: total === 0 && shownModules.length === 0
    property var shownGroups: []             // the modules with results, for the index
    twoPane: true
    function groupTop(i) { return results.groupTop(i) }
    function focusGroup(i) { results.focusGroup(i) }
    title: qsTr("Search")
    // "1 module and 38 settings"
    readonly property string found: {
        var n = shownModules.length, parts = []
        if (n) parts.push(Store.plural(qsTr("%n module(s)", "", n), n))
        if (total) parts.push(Store.plural(qsTr("%n setting(s)", "", total), total))
        return parts.join(qsTr(" and "))
    }
    subtitle: nothing ? "" : qsTr("%1 for “%2”").arg(found).arg(shownQuery)
    toolbarTitle: qsTr("Search")

    // Cleared at once (the page is about to go); anything else once typing pauses.
    onQueryChanged: { sayCount.stop(); if (query === "") refresh(); else settle.restart() }
    Component.onCompleted: if (query !== "") settle.restart()
    Timer { id: settle; interval: 300; onTriggered: sp.refresh() }
    function refresh() {
        settle.stop()
        var q = query, found = q === "" ? [] : Store.search(q)
        shownModules = found.filter(function(g) { return g.named }).map(function(g) { return g.module.id })
        found = found.filter(function(g) { return g.hits.length > 0 })
        results.show(found.map(function(g) {
            var mid = g.module.id
            return { id: mid, title: g.module.name, mid: mid,
                     rows: g.hits.map(function(h) { return { mid: mid, key: h.spec.key, spec: h.spec, context: h.section } }) }
        }))
        if (q !== shownQuery) jump(0)           // the search field stays in view: new results start at the first
        pickedGroup = -1
        shownGroups = found.map(function(g) { return { title: g.module.name, count: g.hits.length, module: g.module } })
        shownQuery = q
        if (q !== "") sayCount.restart()
    }

    // The count, said once typing has paused for a second (a status message: focus stays where it
    // is). Never key by key: a screen reader would talk over the letters it echoes.
    readonly property string countWords: nothing ? qsTr("Nothing matches “%1”").arg(shownQuery) : qsTr("%1 found").arg(found)
    Timer {
        id: sayCount
        interval: 700
        onTriggered: if (sp.shownQuery !== "") sp.focusHeading.Accessible.announce(sp.countWords)
    }

    aside: PageIndex {
        visible: sp.beside && sp.longBody && count > 1
        width: parent.width
        page: sp
        groups: sp.shownGroups
    }

    Column {
        visible: sp.shownQuery !== "" && sp.nothing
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
            text: qsTr("Nothing matches “%1”").arg(sp.shownQuery)
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            dim: true
            text: Theme.tidy(qsTr("Try another word, like “panel” or “glass”, or pick a module on the left."))
        }
    }

    Card {
        visible: sp.shownModules.length > 0
        width: parent.width
        height: modulesCol.height
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Modules")
        Column {
            id: modulesCol
            width: parent.width
            Repeater {
                model: sp.shownModules
                ActionRow {
                    required property string modelData
                    required property int index
                    readonly property var m: Store.module(modelData)
                    objectName: "found-" + modelData
                    module: m
                    title: m ? m.name : ""
                    subtitle: m ? m.summary : ""
                    last: index === sp.shownModules.length - 1
                    Accessible.name: qsTr("Open %1").arg(title)
                    onClicked: sp.navigate(modelData)
                }
            }
        }
    }

    RowList {
        id: results
        objectName: "rows"
        flick: sp
        moduleGroups: true
        onFocusDropped: sp.focusTitle(true)     // nothing matches now: the page's title, then the field
    }
}
