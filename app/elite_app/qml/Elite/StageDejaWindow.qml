import QtQuick

// Deja Window preview: where an app's window was when it closed (the outline), and where it opens
// next: there again while it remembers windows, else wherever GNOME puts it. Its icon sits in the
// top bar when the setting asks for it.
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of a window opening again, with these settings")
    implicitHeight: 252
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("deja-window", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "deja-window"
    readonly property bool works: running && v("functionality-enabled") !== false
    readonly property bool indicator: running && v("show-indicator") === true
    readonly property bool darkGlass: Theme.dark
    readonly property color ink: darkGlass ? "#f4f5f9" : "#1a1b20"
    settingOff: v("functionality-enabled") === false
    onText: qsTr("The outline is where you closed the window. It opens there again, at the size it had.")
    offText: qsTr("The outline is where you closed the window. While this is off, GNOME picks where it opens.")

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
            Rectangle {     // its icon in the top bar
                visible: st.indicator
                width: 28; height: 20; radius: 10
                color: Theme.alpha(st.ink, 0.18)
                anchors.verticalCenter: parent.verticalCenter
                Icon { anchors.centerIn: parent; name: "history"; size: 12; color: st.ink }
            }
            Icon { name: "wifi"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Icon { name: "battery-full"; size: 13; color: st.ink; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "14:32"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Theme.semibold
                   anchors.verticalCenter: parent.verticalCenter }
        }
    }

    Rectangle {     // where it was closed
        id: was
        x: Math.round(st.width * 0.5)
        y: 52
        width: Math.round(st.width * 0.42)
        height: 176
        radius: 12
        color: Theme.alpha(st.ink, 0.06)
        border.width: 1.5
        border.color: Theme.alpha(st.ink, 0.5)
    }
    Rectangle {     // where it opens
        id: win
        x: st.works ? was.x + 5 : Math.round(st.width * 0.08)
        y: st.works ? was.y + 5 : 66
        width: st.works ? was.width - 10 : Math.round(st.width * 0.34)
        height: st.works ? was.height - 10 : 132
        radius: 9
        color: Theme.dark ? "#26282e" : "#fbfbfd"
        border.width: Theme.hairline
        border.color: Theme.alpha(st.ink, 0.25)
        clip: true
        Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Rectangle { x: 10; y: 10; width: 60; height: 6; radius: 3; color: Theme.alpha(st.ink, 0.35) }
        Icon { x: win.width - 20; y: 7; name: "x"; size: 11; color: Theme.alpha(st.ink, 0.6) }
        Rectangle { y: 26; width: win.width; height: Theme.hairline; color: Theme.alpha(st.ink, 0.12) }
        Repeater {
            model: [0.7, 0.85, 0.55, 0.78]
            Rectangle {
                required property real modelData
                required property int index
                x: 14; y: 42 + index * 18
                width: (win.width - 28) * modelData; height: 7; radius: 3.5
                color: Theme.alpha(st.ink, 0.16)
            }
        }
    }
}
