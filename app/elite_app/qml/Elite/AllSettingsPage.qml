import QtQuick
import QtQuick.Templates as T

// Every setting a module has, in groups, with a filter. Reached from "All settings".
// The filter follows the typing once it pauses, and only rows near the view are made (RowList),
// so even Dash to Panel's 173 open at once and filter without a stall (review round 8). It matches
// as search does: every word, in a setting's title, subtitle, key ("show-indicator") or group.
Page {
    id: ap
    property string moduleId: "dash-to-panel"
    readonly property var mod: Store.module(moduleId)
    property url wallpaper: ""
    property var shownGroups: []             // the groups on screen, for the index
    twoPane: true
    asideWants: stage.wants
    function groupTop(i) { return list.groupTop(i) }
    function focusGroup(i) { list.focusGroup(i) }
    property string filter: ""               // what is typed
    property string shownFilter: ""          // what the rows on screen are for
    title: qsTr("All settings")
    subtitle: qsTr("%1 · %2 settings").arg(mod.name).arg(mod.settingCount)
    Accessible.name: qsTr("All settings for %1").arg(mod.name)
    backTo: moduleId
    backLabel: mod.name
    toolbarModule: mod
    function matches(r, group, words) {
        if (!words.length) return true
        return Store.hasWords((r.title + " " + (r.subtitle || "") + " " + (r.key || "") + " " + group).toLowerCase(), words)
    }
    // Before the page is let go: no row is left half made (RowList.finishMaking).
    function finishMaking() { list.finishMaking() }
    function refresh() {
        settle.stop()
        var words = Store.queryWords(filter), groups = []
        for (var s = 0; s < mod.sections.length; s++) {
            var sec = mod.sections[s], rows = []
            for (var r = 0; r < sec.rows.length; r++)
                if (matches(sec.rows[r], sec.title, words)) rows.push({ mid: moduleId, key: sec.rows[r].key, spec: sec.rows[r], context: "" })
            if (rows.length) groups.push({ id: "s" + s, title: sec.title, rows: rows })
        }
        if (filter !== shownFilter) jump(0)     // the filter may stay in view while the settings scroll: they start over
        list.show(groups)
        pickedGroup = -1
        shownGroups = groups.map(function(g) { return { title: g.title, count: g.rows.length } })
        shownFilter = filter
        if (filter !== "") sayCount.restart()
    }
    onFilterChanged: { sayCount.stop(); settle.restart() }
    Timer { id: settle; interval: 300; onTriggered: ap.refresh() }
    Component.onCompleted: refresh()

    // How many match, said once typing has paused for a second (focus stays where it is). Never
    // key by key: a screen reader would talk over the letters it echoes.
    readonly property string countWords: shownFilter === "" ? ""
        : list.total ? Store.plural(qsTr("%n setting(s) match", "", list.total), list.total)
                     : qsTr("No settings match “%1”").arg(shownFilter.trim())
    Timer {
        id: sayCount
        interval: 700
        onTriggered: if (ap.countWords !== "") ap.focusHeading.Accessible.announce(ap.countWords)
    }

    aside: [
      SearchField {
        id: filterField
        objectName: "allSettingsFilter"
        onChrome: false
        width: Math.min(parent.width, 360)
        hint: qsTr("Filter %1 settings").arg(ap.mod.settingCount)
        onTextChanged: ap.filter = text
        // Tab right after typing: the rows catch up with the filter first, so Tab lands on a row
        // that matches (and a screen reader never reads one that is about to go).
        // With the preview and the index in between (two panes), it goes there directly.
        Keys.onTabPressed: function(e) {
            if (settle.running) ap.refresh()
            if (ap.beside && ap.shownFilter !== "" && list.total > 0) list.focusGroup(0)
            else e.accepted = false
        }
      },
      ModuleStage {     // the preview follows any of them, so it stays in view where there is room
        id: stage
        width: parent.width
        visible: ap.beside && has
        moduleId: ap.beside ? ap.moduleId : ""
        wallpaper: ap.wallpaper
        magnify: true
      },
      PageIndex {
        visible: ap.beside && ap.longBody && count > 1
        width: parent.width
        page: ap
        groups: ap.shownGroups
      }
    ]

    Column {   // nothing matches: says so, and the next step (as search does)
        objectName: "allSettingsEmpty"
        visible: ap.shownFilter !== "" && list.total === 0
        width: parent.width
        topPadding: Theme.s8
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
            text: qsTr("No settings match “%1”").arg(ap.shownFilter.trim())
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            dim: true
            text: Theme.tidy(qsTr("Try another word, or clear the filter."))
        }
    }

    RowList {
        id: list
        objectName: "rows"
        flick: ap
        onFocusDropped: filterField.forceActiveFocus(Qt.OtherFocusReason)   // nothing matches now
    }
}
