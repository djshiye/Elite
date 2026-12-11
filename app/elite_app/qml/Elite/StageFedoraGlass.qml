import QtQuick

// Fedora Glass preview: a quick-settings menu and the panel, in glass made from the settings
// on this page (frost, tint, tint strength, corner radius, rim light, panel style and margin).
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the glass, with these settings")
    implicitHeight: 236
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "fedora-glass"
    readonly property bool on: running
    readonly property bool solid: !on || !!v("reduce_transparency")
    readonly property bool darkScheme: v("scheme") === "dark" || (v("scheme") === "auto" && Theme.dark)
    readonly property bool floating: v("panel_style") === "floating"
    readonly property real margin: floating ? Number(v("panel_margin")) : 0
    readonly property real r: Number(v("radius"))
    readonly property color ink: darkScheme ? "#f4f5f9" : "#1a1b20"
    onText: qsTr("Preview. Your desktop shows the real glass, with light bending at the rim.")
    offText: qsTr("Fedora Glass is off, so the desktop shows plain surfaces. Settings are kept.")

    Glass {
        id: menu
        backdrop: st.wallpaperItem
        x: st.width - width - 40
        y: 22
        width: 304
        height: 152
        r: st.r
        frost: Number(st.v("frost"))
        tint: st.v("tint")
        tintStrength: Number(st.v("tint_strength"))
        rim: Number(st.v("highlight"))
        vibrancy: Number(st.v("vibrancy"))
        darkScheme: st.darkScheme
        solid: st.solid
        // quick settings, sketched: two toggles, a slider, a row of small buttons
        Grid {
            x: 14; y: 14
            columns: 2
            spacing: 10
            Repeater {
                model: [true, false, false, true]
                Rectangle {
                    required property bool modelData
                    required property int index
                    width: (menu.width - 38) / 2
                    height: 34
                    radius: Math.min(17, Math.max(6, st.r * 0.9))
                    color: modelData ? Theme.accentFill : Qt.rgba(st.darkScheme ? 1 : 0, st.darkScheme ? 1 : 0, st.darkScheme ? 1 : 0, 0.12)
                    Icon {
                        x: 12
                        anchors.verticalCenter: parent.verticalCenter
                        name: ["wifi", "sparkles", "monitor", "volume-2"][parent.index]
                        size: 15
                        color: parent.modelData ? Theme.onAccent : st.ink
                    }
                    Rectangle {
                        x: 36
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width * 0.42
                        height: 6
                        radius: 3
                        color: parent.modelData ? Theme.alpha(Theme.onAccent, 0.85) : Theme.alpha(st.ink, 0.55)
                    }
                }
            }
        }
        Rectangle {   // a slider
            x: 14
            y: menu.height - 30
            width: menu.width - 28
            height: 6
            radius: 3
            color: Theme.alpha(st.ink, 0.18)
            Rectangle { width: parent.width * 0.62; height: parent.height; radius: 3; color: st.ink; opacity: 0.85 }
            Rectangle { x: parent.width * 0.62 - 8; y: -5; width: 16; height: 16; radius: 8; color: "#ffffff" }
        }
    }

    Glass {
        id: panel
        backdrop: st.wallpaperItem
        x: st.margin
        y: st.implicitHeight - height - st.margin
        width: st.width - 2 * st.margin
        height: 40
        r: st.floating ? st.r : 0
        squareBottom: !st.floating
        frost: Number(st.v("frost"))
        tint: st.v("tint")
        tintStrength: Number(st.v("tint_strength"))
        rim: Number(st.v("highlight"))
        vibrancy: Number(st.v("vibrancy"))
        darkScheme: st.darkScheme
        solid: st.solid || !st.v("glass_panel")
        Row {
            x: 12
            height: parent.height
            spacing: 8
            Repeater {
                model: ["#5b8def", "#e8a33d", "#46a37a", "#9a6fdc"]
                Rectangle {
                    required property string modelData
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24; height: 24; radius: 7
                    color: modelData
                    Rectangle { anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: "#59ffffff" }
                }
            }
        }
        Text {
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            text: "14:32"
            color: st.ink
            font.family: Theme.fontFamily
            font.pixelSize: 13
            font.weight: Theme.semibold
            font.features: { "tnum": 1 }
        }
    }
}
