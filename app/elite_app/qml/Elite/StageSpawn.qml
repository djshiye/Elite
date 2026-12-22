import QtQuick

// Spawn preview: the panel with Spawn's button where it is set to sit, and the menu open over it,
// drawn from the settings on this page: classic (two panes) or grid layout, pinned apps as a list
// or a grid at the item size, your picture round, square or left out, the search field at the top,
// the bottom, or the end nearest the panel. The panel is where Dash to Panel puts it.
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the Spawn menu, with these settings")
    implicitHeight: 288
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("spawn", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "spawn"
    readonly property bool grid: v("layout-style") === "Grid"
    readonly property bool pinGrid: v("pinned-apps-display") === "Grid"
    readonly property string size: String(v("pinned-item-size"))
    readonly property real rowH: size === "Large" ? 28 : size === "Comfortable" ? 24 : 20
    readonly property bool avatar: !!v("show-user-avatar")
    readonly property bool roundAvatar: v("avatar-style") !== "Square"
    readonly property string at: String(v("position-in-panel"))
    readonly property string look: String(v("menu-button-appearance"))
    readonly property string label: String(v("menu-button-text") || "Apps")
    // The panel is at the bottom when Dash to Panel is on and puts it there; otherwise at the top.
    readonly property bool panelLow: { rev; return Store.status("dash-to-panel").state === "on"
                                       && Store.value("dash-to-panel", "panel-positions") === "BOTTOM" }
    readonly property bool searchTop: { var s = String(v("search-entry-location"))
                                        return s === "Top" || (s === "Auto" && !panelLow) }
    readonly property real ph: 30
    // The glass is dark or light with the app, as the wallpaper under it is: words on it then always
    // read (dark glass on the light wallpaper left white text at 1.2:1).
    readonly property bool darkGlass: Theme.dark
    readonly property color ink: darkGlass ? "#f4f5f9" : "#1a1b20"
    readonly property color faint: Theme.alpha(ink, 0.14)
    readonly property color line: Theme.alpha(ink, 0.30)
    readonly property var tiles: ["#5b8def", "#e8a33d", "#46a37a", "#9a6fdc", "#d9534f", "#3fb6c8", "#c7a03b", "#7c8a99"]
    onText: qsTr("Preview with stand-in apps. The panel sits where Dash to Panel puts it.")
    offText: qsTr("Spawn is off, so the panel has no Spawn button. Settings are kept.")

    Glass {
        id: bar
        backdrop: st.wallpaperItem
        width: st.width
        height: st.ph
        y: st.panelLow ? st.implicitHeight - height : 0
        r: 0
        squareBottom: true
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
        Text { anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
               visible: st.at !== "Right"
               text: "14:32"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Theme.semibold
               font.features: { "tnum": 1 } }
    }
    Rectangle {     // Spawn's button, open
        id: button
        visible: st.look !== "None"
        height: 22
        width: btnRow.width + 16
        radius: 11
        y: bar.y + (bar.height - height) / 2
        x: st.at === "Center" ? (st.width - width) / 2 : st.at === "Right" ? st.width - width - 12 : 12
        color: Theme.alpha(st.ink, 0.18)
        Row {
            id: btnRow
            anchors.centerIn: parent
            spacing: 6
            layoutDirection: st.look === "Text_Icon" ? Qt.RightToLeft : Qt.LeftToRight
            Rectangle {
                visible: st.look !== "Text"
                width: 13; height: 13; radius: 3
                anchors.verticalCenter: parent.verticalCenter
                color: "transparent"
                Grid { anchors.centerIn: parent; columns: 2; spacing: 2
                       Repeater { model: 4; Rectangle { width: 5; height: 5; radius: 2.5; color: st.ink } } }
            }
            Text {
                visible: st.look === "Text" || st.look === "Icon_Text" || st.look === "Text_Icon"
                anchors.verticalCenter: parent.verticalCenter
                text: st.label
                textFormat: Text.PlainText
                color: st.ink
                font.family: Theme.fontFamily
                font.pixelSize: 11
                font.weight: Theme.semibold
            }
        }
    }

    Glass {
        id: menu
        backdrop: st.wallpaperItem
        width: st.grid ? 290 : 400
        height: st.implicitHeight - st.ph - 16
        x: Math.max(8, Math.min(st.width - width - 8,
                                st.at === "Center" ? (st.width - width) / 2 : st.at === "Right" ? st.width - width - 8 : 8))
        y: st.panelLow ? 8 : st.ph + 8
        r: 14
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
        Behavior on width { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }

        Rectangle {     // the search field
            id: search
            x: 12
            width: st.grid ? parent.width - 24 : 220
            height: 24
            radius: 12
            y: st.searchTop || st.grid ? 12 : parent.height - height - 12
            color: st.faint
            Icon { x: 8; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 11; color: Theme.alpha(st.ink, 0.7) }
            Text { x: 26; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Type to search"); color: Theme.alpha(st.ink, 0.55)
                   font.family: Theme.fontFamily; font.pixelSize: 10 }
        }

        // ---- pinned apps: a list at the item size, or a grid of tiles
        Item {
            id: pins
            x: 12
            width: st.grid ? parent.width - 24 : 220
            y: st.searchTop || st.grid ? search.y + search.height + 10 : 12
            height: (st.grid ? parent.height - 44 : parent.height - 24 - 34) - (st.grid ? search.height + 10 : 0)
            clip: true
            Column {
                visible: !st.pinGrid && !st.grid
                spacing: 2
                Repeater {
                    model: 8
                    Item {
                        required property int index
                        width: pins.width
                        height: st.rowH
                        Rectangle { width: st.rowH - 6; height: st.rowH - 6; y: 3; radius: 5; color: st.tiles[index] }
                        Rectangle { x: st.rowH + 2; anchors.verticalCenter: parent.verticalCenter
                                    width: [96, 70, 110, 84, 64, 100, 76, 90][index]; height: 4; radius: 2; color: st.line }
                    }
                }
            }
            Grid {
                visible: st.pinGrid || st.grid
                columns: Math.max(1, Math.floor((pins.width + 8) / (st.rowH + 14 + 8)))
                spacing: 8
                Repeater {
                    model: 16
                    Item {
                        required property int index
                        width: st.rowH + 14
                        height: st.rowH + 18
                        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: st.rowH + 4; height: st.rowH + 4
                                    radius: 7; color: st.tiles[index % 8] }
                        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: st.rowH + 10; width: st.rowH; height: 3
                                    radius: 1.5; color: st.line }
                    }
                }
            }
        }

        // ---- you, your folders and the power buttons: a right pane (classic) or a row at the bottom (grid)
        Item {
            visible: !st.grid
            x: 248
            width: parent.width - x - 12
            height: parent.height
            Rectangle { x: -12; y: 12; width: Theme.hairline; height: parent.height - 24; color: st.faint }
            Row {
                visible: st.avatar
                y: 14
                spacing: 8
                Rectangle { width: 28; height: 28; radius: st.roundAvatar ? 14 : 6; color: Theme.accentFill
                            Rectangle { anchors.centerIn: parent; width: parent.width * 0.4; height: width; radius: width / 2; color: Theme.alpha(Theme.onAccent, 0.8) } }
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 70; height: 5; radius: 2.5; color: st.line }
            }
            Column {
                y: st.avatar ? 56 : 16
                spacing: 12
                Repeater { model: 5; Row { spacing: 8
                    Rectangle { width: 12; height: 12; radius: 3; color: st.faint }
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: [64, 52, 70, 58, 46][index]; height: 4; radius: 2; color: st.line } } }
            }
            Row {
                anchors.bottom: parent.bottom; anchors.bottomMargin: 14
                spacing: 8
                Repeater { model: 4; Rectangle { width: 20; height: 20; radius: 10; color: st.faint
                    Icon { anchors.centerIn: parent; visible: index === 3; name: "power"; size: 10; color: st.ink } } }
            }
        }
        Row {
            visible: st.grid
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 10
            spacing: 10
            Rectangle { visible: st.avatar; width: 22; height: 22; radius: st.roundAvatar ? 11 : 5; color: Theme.accentFill
                            Rectangle { anchors.centerIn: parent; width: parent.width * 0.4; height: width; radius: width / 2; color: Theme.alpha(Theme.onAccent, 0.8) } }
            Repeater { model: 4; Rectangle { width: 22; height: 22; radius: 11; color: st.faint
                Icon { anchors.centerIn: parent; visible: index === 3; name: "power"; size: 10; color: st.ink } } }
        }
    }
}
