import QtQuick

// A small drawing of what a choice does, for PictureChoice: a screen with the panel on one edge,
// a menu laid out one way or the other, icons drawn in colour or in grey. Drawn from rectangles in
// the theme's own colours, so it follows dark, light and high contrast. `lit` is the part the choice
// is about: in the accent while chosen, dim otherwise, so the chosen card reads without colour too.
Item {
    id: sk
    property string name: ""
    property bool chosen: false
    implicitWidth: 80
    implicitHeight: 52
    readonly property string family: name.indexOf("-") > 0 ? name.slice(0, name.indexOf("-")) : name
    readonly property string variant: name.indexOf("-") > 0 ? name.slice(name.indexOf("-") + 1) : ""
    // The page under the drawing, the parts on it, and the part the choice is about.
    readonly property color screen: Theme.dark ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.06)
    readonly property color part: Theme.dark ? Qt.rgba(1, 1, 1, 0.30) : Qt.rgba(0, 0, 0, 0.26)
    readonly property color faint: Theme.dark ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(0, 0, 0, 0.12)
    readonly property color lit: chosen ? Theme.accentControl : (Theme.dark ? Qt.rgba(1, 1, 1, 0.55) : Qt.rgba(0, 0, 0, 0.45))
    readonly property real u: width / 80          // one unit of the 80 x 52 drawing

    // A window in one style, for the style pictures.
    component Win: Item {
        id: win
        property bool darkOne: true
        property bool chosen: false
        readonly property real u: width / 80
        readonly property color ink: darkOne ? "#e8eaef" : "#2a2d35"
        Rectangle { anchors.fill: parent; radius: 6 * win.u; color: win.darkOne ? "#23262e" : "#f4f5f8" }
        Rectangle { x: 6 * win.u; y: 7 * win.u; width: 26 * win.u; height: 4 * win.u; radius: 2 * win.u; color: win.ink; opacity: 0.8 }
        Rectangle { x: 6 * win.u; y: 15 * win.u; width: 40 * win.u; height: 3 * win.u; radius: 1.5 * win.u; color: win.ink; opacity: 0.35 }
        Rectangle { x: 6 * win.u; y: 21 * win.u; width: 32 * win.u; height: 3 * win.u; radius: 1.5 * win.u; color: win.ink; opacity: 0.35 }
        Rectangle { x: 6 * win.u; y: win.height - 13 * win.u; width: 18 * win.u; height: 7 * win.u; radius: 3.5 * win.u
                    color: win.chosen ? Theme.accentControl : (win.darkOne ? "#5b6070" : "#b7bcc8") }
    }

    Rectangle {      // the screen or window everything sits on
        anchors.fill: parent
        radius: 6 * sk.u
        color: sk.screen
        border.width: Theme.highContrast ? 1 : 0
        border.color: Theme.edge
    }
    Loader {
        anchors.fill: parent
        sourceComponent: ({ edge: edgeC, area: areaC, style: styleC, menu: menuC, pins: pinsC, size: sizeC,
                            avatar: avatarC, search: searchC, icons: iconsC, tray: trayC })[sk.family] || null
    }

    // ---- the panel on one edge of the screen, with a few app icons in it
    Component {
        id: edgeC
        Item {
            readonly property bool across: sk.variant === "top" || sk.variant === "bottom"
            readonly property real t: 8 * sk.u
            Rectangle {
                id: bar
                x: sk.variant === "right" ? sk.width - width : 0
                y: sk.variant === "bottom" ? sk.height - height : 0
                width: parent.across ? sk.width : parent.t
                height: parent.across ? parent.t : sk.height
                radius: 3 * sk.u
                color: sk.lit
            }
            Repeater {
                model: 3
                Rectangle {
                    required property int index
                    width: 4 * sk.u
                    height: 4 * sk.u
                    radius: sk.u
                    color: Theme.dark ? "#10131a" : "#ffffff"
                    opacity: 0.85
                    x: parent.across ? bar.x + 8 * sk.u + index * 6 * sk.u : bar.x + (bar.width - width) / 2
                    y: parent.across ? bar.y + (bar.height - height) / 2 : bar.y + 8 * sk.u + index * 6 * sk.u
                }
            }
        }
    }
    // ---- the top bar's three areas, the chosen one holding the button or tray
    Component {
        id: areaC
        Item {
            Rectangle {
                id: strip
                x: 4 * sk.u
                width: sk.width - 8 * sk.u
                y: 19 * sk.u
                height: 14 * sk.u
                radius: 4 * sk.u
                color: sk.faint
            }
            Repeater {
                model: ["left", "center", "right"]
                Rectangle {
                    required property string modelData
                    required property int index
                    readonly property bool on: modelData === sk.variant
                    width: on ? 18 * sk.u : 5 * sk.u
                    height: on ? 8 * sk.u : 5 * sk.u
                    radius: height / 2
                    color: on ? sk.lit : sk.part
                    x: index === 0 ? strip.x + 4 * sk.u
                       : index === 1 ? strip.x + (strip.width - width) / 2
                       : strip.x + strip.width - width - 4 * sk.u
                    y: strip.y + (strip.height - height) / 2
                }
            }
        }
    }
    // ---- a window in the dark style, the light one, or half of each (follow the system)
    Component {
        id: styleC
        Item {
            id: st
            Win { anchors.fill: parent; darkOne: sk.variant !== "light"; chosen: sk.chosen; visible: sk.variant !== "system" }
            Item {       // follow the system: dark on the left, light on the right
                anchors.fill: parent
                visible: sk.variant === "system"
                Item { width: parent.width / 2; height: parent.height; clip: true
                       Win { width: sk.width; height: sk.height; darkOne: true; chosen: sk.chosen } }
                Item { x: parent.width / 2; width: parent.width / 2; height: parent.height; clip: true
                       Win { x: -sk.width / 2; width: sk.width; height: sk.height; darkOne: false; chosen: sk.chosen } }
            }
        }
    }
    // ---- Spawn's menu: two panes (classic) or one column with a grid (grid)
    Component {
        id: menuC
        Item {
            Item {     // classic: app list on the left, you and your folders on the right
                anchors.fill: parent
                visible: sk.variant === "classic"
                Repeater {
                    model: 5
                    Item {
                        required property int index
                        x: 6 * sk.u; y: 6 * sk.u + index * 8 * sk.u
                        Rectangle { width: 5 * sk.u; height: 5 * sk.u; radius: 1.5 * sk.u; color: sk.lit }
                        Rectangle { x: 8 * sk.u; y: 1 * sk.u; width: 26 * sk.u; height: 3 * sk.u; radius: 1.5 * sk.u; color: sk.part }
                    }
                }
                Rectangle { x: 46 * sk.u; y: 4 * sk.u; width: sk.u; height: sk.height - 8 * sk.u; color: sk.faint }
                Rectangle { x: 52 * sk.u; y: 6 * sk.u; width: 8 * sk.u; height: 8 * sk.u; radius: 4 * sk.u; color: sk.part }
                Repeater {
                    model: 3
                    Rectangle {
                        required property int index
                        x: 52 * sk.u; y: 20 * sk.u + index * 7 * sk.u
                        width: 20 * sk.u; height: 3 * sk.u; radius: 1.5 * sk.u; color: sk.part
                    }
                }
            }
            Item {     // grid: search on top, pinned apps as tiles, buttons in a row at the bottom
                anchors.fill: parent
                visible: sk.variant === "grid"
                Rectangle { x: 14 * sk.u; y: 5 * sk.u; width: 52 * sk.u; height: 6 * sk.u; radius: 3 * sk.u; color: sk.faint }
                Grid {
                    x: 18 * sk.u; y: 15 * sk.u
                    columns: 4; spacing: 4 * sk.u
                    Repeater { model: 8; Rectangle { width: 8 * sk.u; height: 8 * sk.u; radius: 2 * sk.u; color: sk.lit } }
                }
                Row {
                    x: 28 * sk.u; y: sk.height - 9 * sk.u
                    spacing: 4 * sk.u
                    Repeater { model: 4; Rectangle { width: 4 * sk.u; height: 4 * sk.u; radius: 2 * sk.u; color: sk.part } }
                }
            }
        }
    }
    // ---- pinned apps as a list or as a grid of tiles
    Component {
        id: pinsC
        Item {
            Repeater {
                model: sk.variant === "list" ? 4 : 0
                Item {
                    required property int index
                    x: 10 * sk.u; y: 7 * sk.u + index * 10 * sk.u
                    Rectangle { width: 7 * sk.u; height: 7 * sk.u; radius: 2 * sk.u; color: sk.lit }
                    Rectangle { x: 11 * sk.u; y: 2 * sk.u; width: 40 * sk.u; height: 3 * sk.u; radius: 1.5 * sk.u; color: sk.part }
                }
            }
            Grid {
                visible: sk.variant === "grid"
                x: 15 * sk.u; y: 8 * sk.u
                columns: 4; spacing: 6 * sk.u
                Repeater { model: 8; Rectangle { width: 9 * sk.u; height: 9 * sk.u; radius: 2.5 * sk.u; color: sk.lit } }
            }
        }
    }
    // ---- pinned item size: the same list with taller rows
    Component {
        id: sizeC
        Item {
            readonly property real rowH: sk.variant === "large" ? 15 : sk.variant === "comfortable" ? 12 : 9.5
            Repeater {
                model: Math.floor(44 / parent.rowH)
                Item {
                    required property int index
                    readonly property real h: parent.rowH * sk.u
                    x: 8 * sk.u; y: 5 * sk.u + index * h
                    Rectangle { width: h - 3 * sk.u; height: h - 3 * sk.u; radius: 2 * sk.u; color: sk.lit }
                    Rectangle { x: h + sk.u; y: (h - 3 * sk.u) / 2 - 1.5 * sk.u; width: 36 * sk.u; height: 3 * sk.u
                                radius: 1.5 * sk.u; color: sk.part }
                }
            }
        }
    }
    // ---- your picture, round or square, with your name beside it
    Component {
        id: avatarC
        Item {
            Rectangle { x: 10 * sk.u; y: 12 * sk.u; width: 28 * sk.u; height: 28 * sk.u
                        radius: sk.variant === "round" ? width / 2 : 5 * sk.u; color: sk.lit }
            Rectangle { x: 44 * sk.u; y: 20 * sk.u; width: 26 * sk.u; height: 4 * sk.u; radius: 2 * sk.u; color: sk.part }
            Rectangle { x: 44 * sk.u; y: 28 * sk.u; width: 18 * sk.u; height: 3 * sk.u; radius: 1.5 * sk.u; color: sk.faint }
        }
    }
    // ---- where the search field sits in the menu; automatic picks the end nearest the panel
    Component {
        id: searchC
        Item {
            Repeater {
                model: 3
                Rectangle {
                    required property int index
                    x: 10 * sk.u; y: 16 * sk.u + index * 7 * sk.u
                    width: 48 * sk.u; height: 3 * sk.u; radius: 1.5 * sk.u; color: sk.faint
                }
            }
            Rectangle {     // at the top
                visible: sk.variant !== "bottom"
                x: 8 * sk.u; y: 4 * sk.u; width: 64 * sk.u; height: 8 * sk.u; radius: 4 * sk.u
                color: sk.variant === "auto" ? "transparent" : sk.lit
                border.width: sk.variant === "auto" ? 1.5 * sk.u : 0
                border.color: sk.lit
            }
            Rectangle {     // at the bottom
                visible: sk.variant !== "top"
                x: 8 * sk.u; y: sk.height - 12 * sk.u; width: 64 * sk.u; height: 8 * sk.u; radius: 4 * sk.u
                color: sk.variant === "auto" ? "transparent" : sk.lit
                border.width: sk.variant === "auto" ? 1.5 * sk.u : 0
                border.color: sk.lit
            }
        }
    }
    // ---- tray icons as the app draws them, in one colour, or in grey
    Component {
        id: iconsC
        Item {
        Row {
            anchors.centerIn: parent
            spacing: 7 * sk.u
            Repeater {
                model: ["#f5a524", "#2fb36d", "#3b82f6"]
                Rectangle {
                    required property string modelData
                    required property int index
                    width: 14 * sk.u; height: 14 * sk.u; radius: 7 * sk.u
                    color: sk.variant === "original" ? modelData
                         : sk.variant === "symbolic" ? (Theme.dark ? "#e8eaef" : "#2a2d35")
                         : Qt.hsla(0, 0, [0.62, 0.48, 0.55][index], 1)
                    opacity: sk.chosen || sk.variant !== "original" ? 1 : 0.8
                    Rectangle {   // the glyph in the middle
                        anchors.centerIn: parent
                        width: 5 * sk.u; height: 5 * sk.u; radius: 1.5 * sk.u
                        color: sk.variant === "symbolic" ? (Theme.dark ? "#23262e" : "#f4f5f8") : Qt.rgba(1, 1, 1, 0.85)
                    }
                }
            }
        }
        }
    }
    // ---- the tray's background: nothing, or a glass pill behind the icons
    Component {
        id: trayC
        Item {
            Rectangle { x: 0; y: 18 * sk.u; width: sk.width; height: 16 * sk.u; color: sk.faint }
            Rectangle {
                visible: sk.variant === "pill"
                x: 14 * sk.u; y: 20 * sk.u; width: 52 * sk.u; height: 12 * sk.u; radius: 6 * sk.u
                color: Theme.dark ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.75)
                border.width: Theme.hairline
                border.color: sk.chosen ? Theme.accentControl : sk.part
            }
            Row {
                x: 20 * sk.u; y: 23 * sk.u
                spacing: 6 * sk.u
                Repeater { model: 4; Rectangle { width: 6 * sk.u; height: 6 * sk.u; radius: 3 * sk.u; color: sk.lit } }
            }
        }
    }
}
