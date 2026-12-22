import QtQuick

// SoundMix preview: its popup under the panel, with stand-in apps, drawn from the settings on this
// page: the output volume at the top, paused apps kept or left out, live level meters, and volumes
// past 100% with a mark at 100. Beside it, the keys that open the popup.
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the SoundMix popup, with these settings")
    implicitHeight: 252
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("soundmix", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "soundmix"
    readonly property bool output: !!v("show-output")
    readonly property bool inactive: !!v("show-inactive")
    readonly property bool meters: !!v("show-meters")
    readonly property bool over: !!v("allow-overamplify")
    readonly property real most: over ? 1.5 : 1.0
    // The glass is dark or light with the app, as the wallpaper under it is: words on it then always
    // read (dark glass on the light wallpaper left white text at 1.2:1).
    readonly property bool darkGlass: Theme.dark
    readonly property color ink: darkGlass ? "#f4f5f9" : "#1a1b20"
    // Set only when the keys really change: a new list on every write would make its keycaps again,
    // and every part made or let go is news to a screen reader (hundreds per key press, read late).
    property var keys: []
    onRevChanged: syncKeys()
    Component.onCompleted: syncKeys()
    function syncKeys() {
        var a = v("toggle-popup") || [], k = a.length ? Store.accelKeys(a[0]) : []
        if (JSON.stringify(k) !== JSON.stringify(keys)) keys = k
    }
    // Stand-in apps: two playing, one paused. Volumes as SoundMix shows them, 0 to 1 (1.5 when allowed).
    // A fixed list (the paused one hides): rows made once, never again on a write.
    readonly property var apps: [
        { name: qsTr("Web browser"), color: "#e8743b", vol: 0.8, level: 0.55, playing: true },
        { name: qsTr("Music"), color: "#1db954", vol: 1.0, level: 0.82, playing: true },
        { name: qsTr("Video call"), color: "#5865f2", vol: 0.65, level: 0, playing: false }
    ]
    onText: qsTr("Preview with stand-in apps. Your popup lists the apps playing sound now.")
    offText: qsTr("SoundMix is off, so the panel has no per-app volume. Settings are kept.")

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
            Rectangle {     // SoundMix's own button, open
                width: 28; height: 20; radius: 10
                color: Theme.alpha(st.ink, 0.18)
                Icon { anchors.centerIn: parent; name: "sliders-horizontal"; size: 13; color: st.ink }
            }
            Icon { name: "wifi"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Icon { name: "battery-full"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "14:32"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Theme.semibold
                   font.features: { "tnum": 1 }; anchors.verticalCenter: parent.verticalCenter }
        }
    }

    // One volume line: an icon, a name, a slider with its percentage, and a meter under it.
    component VolumeRow: Item {
        id: vr
        property Item stage
        property string name
        property string glyph: ""
        property color tile: "#888888"
        property real vol: 0.5
        property real level: 0
        property bool playing: true
        width: 316
        height: 40
        opacity: playing ? 1 : 0.55
        Rectangle {
            x: 12; anchors.verticalCenter: parent.verticalCenter
            width: 24; height: 24; radius: vr.glyph !== "" ? 12 : 7
            color: vr.glyph !== "" ? Theme.alpha(vr.stage.ink, 0.14) : vr.tile
            Icon { visible: vr.glyph !== ""; anchors.centerIn: parent; name: vr.glyph || "volume-2"; size: 13; color: vr.stage.ink }
            Rectangle { visible: vr.glyph === ""; anchors.centerIn: parent; width: 9; height: 9; radius: 4.5; color: "#66ffffff" }
        }
        Text {
            x: 46; y: 4
            text: vr.playing ? vr.name : qsTr("%1 · paused").arg(vr.name)
            textFormat: Text.PlainText
            color: vr.stage.ink
            font.family: Theme.fontFamily
            font.pixelSize: 11
            font.weight: Theme.semibold
        }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 12; y: 4
            text: Math.round(vr.vol * 100) + "%"
            textFormat: Text.PlainText
            color: Theme.alpha(vr.stage.ink, 0.75)
            font.family: Theme.fontFamily
            font.pixelSize: 11
            font.features: { "tnum": 1 }
        }
        Item {      // the slider; with volumes past 100% allowed, a mark where 100% is
            id: track
            x: 46; y: 22
            width: parent.width - 46 - 12
            height: 4
            Rectangle { anchors.fill: parent; radius: 2; color: Theme.alpha(vr.stage.ink, 0.18) }
            Rectangle { width: parent.width * Math.min(1, vr.vol / vr.stage.most); height: parent.height; radius: 2
                        color: vr.vol > 1 ? Theme.warning : Theme.accentFill }
            Rectangle { visible: vr.stage.over; x: parent.width / vr.stage.most - 1; y: -3; width: 2; height: 10; radius: 1
                        color: Theme.alpha(vr.stage.ink, 0.6) }
            Rectangle { x: parent.width * Math.min(1, vr.vol / vr.stage.most) - 6; y: -4; width: 12; height: 12; radius: 6
                        color: "#ffffff"; border.width: Theme.hairline; border.color: Theme.alpha("#000000", 0.2) }
        }
        Rectangle {     // the live level meter
            visible: vr.stage.meters
            x: track.x; y: 32
            width: track.width
            height: 3
            radius: 1.5
            color: Theme.alpha(vr.stage.ink, 0.08)
            Rectangle {
                width: parent.width * vr.level
                height: parent.height
                radius: 1.5
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Theme.success }
                    GradientStop { position: 1; color: vr.level > 0.75 ? Theme.warning : Theme.success }
                }
            }
        }
    }

    Glass {
        id: popup
        backdrop: st.wallpaperItem
        width: 316
        height: col.height + 16
        x: st.width - width - (st.width < 700 ? 24 : 96)
        y: bar.height + 8
        r: 14
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
        Behavior on height { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
        Column {
            id: col
            y: 8
            width: parent.width
            VolumeRow { visible: st.output; stage: st; name: qsTr("Speakers"); glyph: "volume-2"; vol: 0.7; level: 0.6 }
            Rectangle { visible: st.output; x: 12; width: parent.width - 24; height: Theme.hairline; color: Theme.alpha(st.ink, 0.15) }
            Repeater {
                model: st.apps
                VolumeRow {
                    required property var modelData
                    required property int index
                    visible: modelData.playing || st.inactive
                    stage: st
                    name: modelData.name
                    tile: modelData.color
                    vol: index === 1 && st.over ? 1.2 : modelData.vol
                    level: modelData.playing ? modelData.level : 0
                    playing: modelData.playing
                }
            }
        }
    }

    // A card behind the words, so they read on any wallpaper in either style
    // (the ink is the glass's: on the bare wallpaper it fell to 1.2:1 in light mode).
    Rectangle {     // plain, not blurred: the stage keeps to its draw budget
        id: hintCard
        visible: st.keys.length > 0
        x: 24
        y: bar.height + 16
        width: hint.width + 2 * Theme.s3
        height: hint.height + 2 * Theme.s3
        radius: 12
        color: st.darkGlass ? Qt.rgba(0.12, 0.13, 0.15, 0.78) : Qt.rgba(0.96, 0.97, 0.98, 0.86)
        border.width: Theme.hairline
        border.color: Theme.alpha(st.ink, 0.16)
    }
    Column {
        id: hint
        visible: st.keys.length > 0
        x: hintCard.x + Theme.s3
        y: hintCard.y + Theme.s3
        spacing: Theme.s2
        Row {
            spacing: 4
            Repeater { model: st.keys; Keycap { required property string modelData; text: modelData } }
        }
        Text {
            text: qsTr("opens the popup")
            color: st.ink
            opacity: 1
            font.family: Theme.fontFamily
            font.pixelSize: 12
        }
    }
}
