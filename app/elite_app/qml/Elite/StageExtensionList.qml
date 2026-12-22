import QtQuick

// Extension List preview: its menu in the top bar with stand-in entries. Each has a check while it is on
// and a button at its end; the ones you ignore are left out or dimmed; the toolbar has the buttons you
// keep. In the menu for the ignore list, the button at the end leaves an entry out or brings it back.
// Glyphs are what its symbolic icons show (its const.js, extension.js).
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the extensions menu, with these settings")
    implicitHeight: 268
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("extension-list", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "extension-list"
    readonly property bool darkGlass: Theme.dark
    readonly property color ink: darkGlass ? "#f4f5f9" : "#1a1b20"
    readonly property bool tips: v("enable-tooltip") !== false
    readonly property bool filters: v("enable-filter") !== false
    readonly property bool ignoring: v("ignore-menu") === true          // the menu picks what to ignore
    readonly property int tail: Number(v("button-icon")) || 0
    readonly property string tailGlyph: ["settings", "trash-2", "house"][tail] || "settings"
    readonly property bool tools: toolRep.model.some(function(t) { return t.on })
    onText: qsTr("Preview with stand-in entries. Your menu lists the extensions you have.")
    offText: qsTr("Extension List is off, so its menu isn’t in the top bar. Settings are kept.")

    Glass {
        id: bar
        backdrop: st.wallpaperItem
        width: st.width
        height: 30
        r: 0
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            Rectangle {
                visible: st.running
                width: 28; height: 20; radius: 10
                color: Theme.alpha(st.ink, 0.18)
                anchors.verticalCenter: parent.verticalCenter
                Icon { anchors.centerIn: parent; name: "puzzle"; size: 12; color: st.ink }
            }
            Icon { name: "wifi"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Icon { name: "battery-full"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "14:32"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Theme.semibold
                   anchors.verticalCenter: parent.verticalCenter }
        }
    }

    Glass {
        id: popup
        visible: st.running
        backdrop: st.wallpaperItem
        width: 300
        height: col.height + 16
        x: Math.round((st.width - width) * 0.72)
        y: bar.height + 8
        r: 14
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
        Column {
            id: col
            y: 8
            width: parent.width
            Repeater {
                model: [ { name: "Clipperino", on: true, ignored: false }, { name: "Dash to Panel", on: true, ignored: false },
                         { name: "Spawn", on: true, ignored: false }, { name: "Apps Menu", on: false, ignored: true } ]
                Item {
                    id: entry
                    required property var modelData
                    visible: !modelData.ignored || !st.filters || st.ignoring
                    width: col.width
                    height: 30
                    Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; visible: entry.modelData.on
                           name: "check"; size: 13; color: st.ink }
                    Text {
                        x: 38; width: parent.width - 80; anchors.verticalCenter: parent.verticalCenter
                        text: entry.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight
                        color: entry.modelData.ignored ? Theme.alpha(st.ink, 0.6) : st.ink
                        font.family: Theme.fontFamily; font.pixelSize: 13
                    }
                    Icon {
                        objectName: "tail-" + entry.modelData.name
                        x: parent.width - 28; anchors.verticalCenter: parent.verticalCenter
                        name: !st.ignoring ? st.tailGlyph : entry.modelData.ignored ? "eye" : "eye-off"
                        size: 13; color: Theme.alpha(st.ink, 0.75)
                    }
                }
            }
            Rectangle { visible: st.tools; x: 12; width: parent.width - 24; height: Theme.hairline; color: Theme.alpha(st.ink, 0.15) }
            Item {
                visible: st.tools
                width: parent.width
                height: 38
                Row {
                    anchors.centerIn: parent
                    spacing: 14
                    Repeater {
                        id: toolRep
                        model: { st.rev; return [
                            { on: st.v("extension-button") !== false, glyph: "puzzle" },
                            { on: st.v("filter-button") !== false, glyph: st.filters ? "zoom-in" : "zoom-out" },
                            { on: st.v("remove-button") !== false, glyph: st.tail === 1 ? "settings" : "trash-2" },
                            { on: st.v("homepage-button") !== false, glyph: st.tail === 2 ? "settings" : "house" },
                            { on: st.v("ignore-button") !== false, glyph: st.ignoring ? "eye-off" : "eye" } ] }
                        Rectangle {
                            required property var modelData
                            visible: modelData.on
                            width: 26; height: 26; radius: 13
                            color: Theme.alpha(st.ink, 0.12)
                            Icon { anchors.centerIn: parent; name: parent.modelData.glyph; size: 13; color: st.ink }
                        }
                    }
                }
            }
        }
    }
    Rectangle {     // a tooltip, as pointing at the first toolbar button shows it
        visible: st.running && st.tips && st.tools
        x: Math.max(12, popup.x - width - 10)
        y: popup.y + popup.height - 38
        width: tip.implicitWidth + 20; height: 24; radius: 8
        color: st.darkGlass ? Qt.rgba(0.12, 0.13, 0.15, 0.9) : Qt.rgba(0.96, 0.97, 0.98, 0.95)
        border.width: Theme.hairline
        border.color: Theme.alpha(st.ink, 0.16)
        Text { id: tip; anchors.centerIn: parent; text: qsTr("Tooltip"); color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 11 }
    }
}
