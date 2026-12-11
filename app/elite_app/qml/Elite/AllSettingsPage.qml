import QtQuick
import QtQuick.Templates as T

// Every setting a module has, in groups, with a filter. Reached from "All settings".
Page {
    id: ap
    property string moduleId: "dash-to-panel"
    readonly property var mod: Store.module(moduleId)
    property string filter: ""
    title: qsTr("All settings")
    subtitle: qsTr("%1 · %2 settings").arg(mod.name).arg(mod.settingCount)
    Accessible.name: qsTr("All settings for %1").arg(mod.name)
    backTo: moduleId
    backLabel: mod.name
    toolbarModule: mod
    function matches(r) {
        if (!filter) return true
        var q = filter.toLowerCase()
        return (r.title + " " + (r.subtitle || "")).toLowerCase().indexOf(q) >= 0
    }

    SearchField {
        id: filterField
        objectName: "allSettingsFilter"
        onChrome: false
        width: Math.min(parent.width, 360)
        placeholderText: qsTr("Filter %1 settings").arg(ap.mod.settingCount)
        onTextChanged: ap.filter = text
    }

    Repeater {
        model: ap.mod.sections
        Section {
            id: sec
            required property var modelData
            readonly property var shown: sec.modelData.rows.filter(function(r) { return ap.matches(r) })
            visible: shown.length > 0
            width: parent.width
            title: modelData.title
            Repeater {
                model: sec.shown
                SettingRow {
                    required property var modelData
                    required property int index
                    moduleId: ap.moduleId
                    spec: modelData
                    last: index === sec.shown.length - 1
                }
            }
        }
    }
}
