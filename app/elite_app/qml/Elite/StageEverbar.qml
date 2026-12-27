import QtQuick
import QtQuick.Shapes
import "glyphs.js" as Glyphs

// Everbar's taskbar: the panel at its real size and position, with its app icons, running
// dots and colour, in glass when Everglass is on. The middle of the panel is left out.
StageFrame {
    id: st
    atRealSize: true
    wants: 760          // all its apps and its tray at 48 px. Fixed: the page must not move as its settings change
    Accessible.name: qsTr("Preview of the panel at its real size")
    implicitHeight: 176
    readonly property int rev: Store.revision
    // Elite's own defaults, shown while Everbar isn't installed (its settings come with it).
    readonly property var fallback: ({
        "panel-positions": "BOTTOM", "panel-sizes": 44, "appicon-padding": 6, "appicon-margin": 4,
        "appicon-style": "NORMAL", "dot-style-unfocused": "DOTS", "trans-bg-color": "#1e2025",
        "trans-use-custom-opacity": true, "trans-panel-opacity": 0.121, "focus-highlight": true
    })
    function v(k) {
        rev
        const x = Store.value("everbar", k)
        return x === undefined || x === null ? fallback[k] : x
    }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "everbar"
    settingOff: v("parts.bar") === false
    readonly property bool on: running && !settingOff
    readonly property bool glassOn: { rev; return Store.status("fedora-glass").state === "on" && !!g("glass_panel") }
    readonly property bool atTop: String(v("panel-positions")) === "TOP"
    readonly property real size: Math.max(24, Number(v("panel-sizes")))
    readonly property real pad: Math.max(0, Number(v("appicon-padding")))
    readonly property real gap: Math.max(0, Number(v("appicon-margin")))
    readonly property real icon: Math.max(16, size - 2 * pad - 4)
    readonly property string iconStyle: String(v("appicon-style"))
    readonly property string dots: String(v("dot-style-unfocused"))
    readonly property real middleRoom: 26 + 2 * 12   // the middle's mark and a clear space each side
    onText: qsTr("Preview at real size. The middle of the panel is left out.")
    offText: running ? qsTr("The taskbar is off, so GNOME shows its own top bar and dash.")
                     : Store.status("everbar").offer ? qsTr("Everbar is off. Your own panel stays until you switch.")
                     : Store.status("everbar").offer ? qsTr("Everbar is off. Your desktop stays as it is until you switch.")
                     : qsTr("Everbar is off, so GNOME shows its own top bar and dash.")

    Glass {
        id: panelGlass
        visible: st.on
        backdrop: st.wallpaperItem
        width: st.width
        height: st.size
        y: st.atTop ? 0 : st.implicitHeight - height
        r: 0
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        darkScheme: true
        solid: !st.glassOn
        opacity: st.glassOn ? 1 : 0
    }
    Rectangle {   // Everbar's own colour and opacity
        visible: st.on
        width: st.width
        height: st.size
        y: panelGlass.y
        color: st.v("trans-bg-color")
        opacity: st.v("trans-use-custom-opacity") ? Number(st.v("trans-panel-opacity")) : 0.8
    }

    Item {
        visible: st.on
        width: st.width
        height: st.size
        y: panelGlass.y
        // Spawn's button
        Item {
            id: spawnBtn
            objectName: "dtpSpawn"
            x: 6
            width: st.size; height: st.size
            Shape {
                id: sg
                readonly property real s: Math.round(st.size * 0.55)
                width: s; height: s
                anchors.centerIn: parent
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    fillColor: "#f4f5f9"; strokeColor: "transparent"
                    scale: Qt.size(sg.s / 24, sg.s / 24)
                    PathSvg { path: Glyphs.modules["spawn"].white }
                }
                ShapePath {
                    fillColor: "#a6f4f5f9"; strokeColor: "transparent"
                    scale: Qt.size(sg.s / 24, sg.s / 24)
                    PathSvg { path: Glyphs.modules["spawn"].dim }
                }
            }
        }
        // The apps take what the tray leaves, less room for the left-out middle: a narrow window shows
        // fewer of them, so nothing is ever drawn over the tray.
        Row {
            id: apps
            objectName: "dtpApps"
            readonly property real slot: st.icon + 2 * st.pad
            function fitIn(room) { return Math.max(0, Math.floor((room + st.gap) / (slot + st.gap))) }
            // With the middle's mark if at least one app fits beside it, else the mark gives way to the app.
            readonly property int fits: fitIn(tray.x - x - st.middleRoom) || fitIn(tray.x - x - 12)
            x: spawnBtn.x + spawnBtn.width + 4
            height: st.size
            spacing: st.gap
            Repeater {
                model: [["#5b8def", 2, true], ["#e8a33d", 1, false], ["#46a37a", 0, false], ["#9a6fdc", 1, false],
                        ["#d8575b", 0, false], ["#7d8796", 1, false], ["#3fa7c4", 0, false]]
                Item {
                    id: app
                    objectName: "dtpApp"
                    required property var modelData
                    required property int index
                    visible: index < apps.fits
                    width: st.icon + 2 * st.pad
                    height: st.size
                    Rectangle {   // the app in front
                        visible: app.modelData[2] && !!st.v("focus-highlight")
                        anchors.fill: parent
                        anchors.topMargin: 3
                        anchors.bottomMargin: 3
                        radius: 8
                        color: "#1fffffff"
                    }
                    Rectangle {
                        id: tile
                        anchors.centerIn: parent
                        width: st.icon; height: st.icon
                        radius: st.icon * 0.24
                        readonly property color c: st.iconStyle === "GRAYSCALE" ? "#8a8d94" : app.modelData[0]
                        visible: st.iconStyle !== "SYMBOLIC"
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.lighter(tile.c, 1.15) }
                            GradientStop { position: 1; color: Qt.darker(tile.c, 1.15) }
                        }
                        Rectangle { anchors.centerIn: parent; width: parent.width * 0.42; height: width; radius: width / 2; color: "#59ffffff" }
                    }
                    Rectangle {
                        visible: st.iconStyle === "SYMBOLIC"
                        anchors.centerIn: parent
                        width: st.icon * 0.6; height: width; radius: width * 0.3
                        color: "transparent"
                        border.width: 2
                        border.color: "#f4f5f9"
                    }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: st.atTop ? 2 : parent.height - 5
                        spacing: 3
                        Repeater {
                            model: app.modelData[1]
                            Rectangle {
                                width: st.dots === "DASHES" ? 8 : 3
                                height: 3
                                radius: st.dots === "SQUARES" ? 0 : 1.5
                                color: app.modelData[2] ? "#f4f5f9" : "#868789"
                            }
                        }
                    }
                }
            }
        }
        Row {
            id: tray
            objectName: "dtpTray"
            // A very narrow preview keeps room for the app in front: the tray's app icons give way
            // first (the leftmost first), then the clock. Wifi, sound and battery always stay.
            readonly property real room: st.width - 14 - apps.x - apps.slot - st.middleRoom
            readonly property bool clockShown: room >= 82 + 60
            readonly property int extrasShown: Math.max(0, Math.min(4, Math.floor((room - 82 - (clockShown ? 60 : 0)) / 32)))
            anchors.right: parent.right
            anchors.rightMargin: 14
            height: st.size
            spacing: 2
            Repeater {
                model: ["message-circle", "cloud", "gamepad-2", "music"]
                Item {
                    objectName: "dtpTrayItem"
                    required property string modelData
                    required property int index
                    visible: index >= 4 - tray.extrasShown
                    width: 30; height: st.size
                    Icon { anchors.centerIn: parent; name: modelData; size: 17; color: "#e6f4f5f9"; weight: 2 }
                }
            }
            Text {
                objectName: "dtpTrayItem"
                visible: tray.clockShown
                width: 58
                height: st.size
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: "14:32"
                color: "#f4f5f9"
                font.family: Theme.fontFamily
                font.pixelSize: 14
                font.weight: Theme.semibold
                font.features: { "tnum": 1 }
            }
            Repeater {
                model: ["wifi", "volume-2", "battery-full"]
                Item {
                    objectName: "dtpTrayItem"
                    required property string modelData
                    width: 26; height: st.size
                    Icon { anchors.centerIn: parent; name: modelData; size: 16; color: "#e6f4f5f9"; weight: 2 }
                }
            }
        }
        Rectangle {   // the left-out middle, halfway between the last app shown and the tray
            objectName: "dtpMiddle"
            visible: tray.x - (apps.x + apps.width) >= st.middleRoom
            x: Math.round((apps.x + apps.width + tray.x - width) / 2)
            anchors.verticalCenter: parent.verticalCenter
            width: 26; height: 2; radius: 1
            color: "#33ffffff"
        }
    }

    // GNOME's own top bar when the taskbar is off.
    Rectangle {
        visible: !st.on
        width: st.width
        height: 30
        color: "#000000"
        Text {
            anchors.centerIn: parent
            text: "14:32"
            color: "#ffffff"
            font.family: Theme.fontFamily
            font.pixelSize: 13
            font.weight: Theme.semibold
        }
    }
}
