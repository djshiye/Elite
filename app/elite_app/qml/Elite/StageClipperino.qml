import QtQuick

// Clipperino preview: the clipboard history popup with stand-in entries, drawn from the settings on
// this page: a banner while recording is paused, copied images kept or left out, and a footer that
// says how much is kept and for how long. Beside it, the keys that open it and what picking does.
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the clipboard history, with these settings")
    implicitHeight: 252
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("clipperino", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "clipperino"
    readonly property bool paused: !!v("pause-recording")
    readonly property bool images: !!v("record-images")
    readonly property bool pastes: !!v("paste-on-select")
    readonly property int keep: Number(v("max-history"))
    readonly property int days: Number(v("expire-days"))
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
        var a = v("toggle-history") || [], k = a.length ? Store.accelKeys(a[0]) : []
        if (JSON.stringify(k) !== JSON.stringify(keys)) keys = k
    }
    readonly property string kept: {
        var n = keep === 1 ? qsTr("Keeps the last entry") : qsTr("Keeps the last %1 entries").arg(keep)
        if (days <= 0) return qsTr("%1 until newer ones push them out.").arg(n)
        var row = Store.row("clipperino", "expire-days")
        return qsTr("%1. Unpinned ones go after %2.").arg(n).arg(row ? Store.fmt(row, days) : days)
    }
    onText: qsTr("Preview with stand-in entries. Your history shows what you copied.")
    offText: qsTr("Clipperino is off, so nothing you copy is kept. Settings are kept.")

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
            Rectangle {     // Clipperino's button, open
                width: 28; height: 20; radius: 10
                color: Theme.alpha(st.ink, 0.18)
                Icon { anchors.centerIn: parent; name: "clipboard-list"; size: 13; color: st.ink }
            }
            Icon { name: "wifi"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Icon { name: "battery-full"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "14:32"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Theme.semibold
                   font.features: { "tnum": 1 }; anchors.verticalCenter: parent.verticalCenter }
        }
    }

    // One entry in the history: text, or a picture with its size.
    component Entry: Item {
        id: en
        property Item stage
        property string text
        property bool pinned: false
        property bool picture: false
        width: 300
        height: 32
        Rectangle {
            visible: en.picture
            x: 12; anchors.verticalCenter: parent.verticalCenter
            width: 38; height: 24; radius: 4
            gradient: Gradient {
                GradientStop { position: 0; color: "#7fb2e8" }
                GradientStop { position: 1; color: "#3c6fa8" }
            }
            Rectangle { x: 6; y: 12; width: 14; height: 12; rotation: 45; color: "#2e5c3e"; opacity: 0.9 }
            Rectangle { x: 22; y: 4; width: 6; height: 6; radius: 3; color: "#ffe38a" }
            clip: true
        }
        Text {
            x: en.picture ? 58 : 12
            width: parent.width - x - (en.pinned ? 64 : 14)
            anchors.verticalCenter: parent.verticalCenter
            text: en.text
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: en.stage.ink
            font.family: en.picture ? Theme.fontFamily : Theme.monoFamily
            font.pixelSize: 11
        }
        Rectangle {     // pinned
            visible: en.pinned
            anchors.right: parent.right; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            width: pinText.implicitWidth + 12; height: 16; radius: 8
            color: Theme.alpha(Theme.accentFill, 0.25)
            Text { id: pinText; anchors.centerIn: parent; text: qsTr("Pinned"); color: en.stage.ink
                   font.family: Theme.fontFamily; font.pixelSize: 9; font.weight: Theme.semibold }
        }
    }

    Glass {
        id: popup
        backdrop: st.wallpaperItem
        width: 300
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
            spacing: 0
            Rectangle {     // search
                x: 10; width: parent.width - 20; height: 26; radius: 13
                color: Theme.alpha(st.ink, 0.10)
                Icon { x: 9; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 12; color: Theme.alpha(st.ink, 0.7) }
                Text { x: 28; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Search history"); color: Theme.alpha(st.ink, 0.55)
                       font.family: Theme.fontFamily; font.pixelSize: 11 }
            }
            Item { width: 1; height: 4 }
            Rectangle {     // paused
                visible: st.paused
                x: 10; width: parent.width - 20; height: 24; radius: 8
                color: Theme.alpha(Theme.warning, 0.22)
                Text { anchors.centerIn: parent; text: qsTr("Recording paused: new copies aren't kept"); color: st.ink
                       font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Theme.semibold }
            }
            Entry { stage: st; text: "git push origin main"; pinned: true }
            Entry { stage: st; text: "https://example.org/docs/getting-started" }
            Entry { stage: st; visible: st.images; picture: true; text: qsTr("Image · 1920 × 1080") }
            Entry { stage: st; text: qsTr("Meeting moved to Thursday at 10") }
            Rectangle { x: 12; width: parent.width - 24; height: Theme.hairline; color: Theme.alpha(st.ink, 0.15) }
            Text {
                x: 12; width: parent.width - 24; topPadding: 6
                text: st.kept
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.alpha(st.ink, 0.7)
                font.family: Theme.fontFamily
                font.pixelSize: 10
            }
        }
    }

    // A card behind the words, so they read on any wallpaper in either style
    // (the ink is the glass's: on the bare wallpaper it fell to 1.2:1 in light mode).
    Rectangle {     // plain, not blurred: the stage keeps to its draw budget
        id: hintCard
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
        x: hintCard.x + Theme.s3
        y: hintCard.y + Theme.s3
        spacing: Theme.s2
        Row {
            visible: st.keys.length > 0
            spacing: 4
            Repeater { model: st.keys; Keycap { required property string modelData; text: modelData } }
        }
        Text {
            text: st.keys.length > 0 ? qsTr("opens your history") : qsTr("No shortcut: open it from the panel")
            textFormat: Text.PlainText
            color: st.ink
            opacity: 1
            font.family: Theme.fontFamily
            font.pixelSize: 12
        }
        Item { width: 1; height: Theme.s2 }
        Text {
            width: Math.min(260, st.width - popup.width - 140)
            wrapMode: Text.Wrap
            text: st.pastes ? qsTr("Picking an entry pastes it into the app you were using.")
                            : qsTr("Picking an entry copies it, ready to paste.")
            textFormat: Text.PlainText
            color: st.ink
            opacity: 1
            font.family: Theme.fontFamily
            font.pixelSize: 12
        }
    }
}
