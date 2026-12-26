import QtQuick
import QtQuick.Templates as T

// Everbar's desktop tweaks: the overview and its panel, with the parts Everbar can show or
// hide. Click a part to hide it, click its faint outline to bring it back; the settings below
// change with it, and a note offers Undo. The panel moves to the bottom, the clock to its side,
// and a notification shows where they are set to. The rows below do the same by keyboard.
StageFrame {
    id: st
    Accessible.name: qsTr("Preview of the overview and panel. Click a part to show or hide it")
    implicitHeight: 252
    readonly property int rev: Store.revision
    readonly property string mid: "everbar"
    readonly property string part: "desktop-tweaks."
    function v(k) { rev; return Store.value(mid, part + k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: mid
    settingOff: { rev; return Store.value(mid, "parts.desktop-tweaks") === false }
    readonly property bool works: running && !settingOff
    readonly property bool panelShown: !!v("panel") || !!v("panel-in-overview")
    readonly property bool panelAtBottom: Number(v("top-panel-position")) === 1
    readonly property int clockAt: Number(v("clock-menu-position"))     // 0 center, 1 right, 2 left
    readonly property int bannerAt: Number(v("notification-banner-position"))
    readonly property real ph: 30
    // The glass is dark or light with the app, as the wallpaper under it is: words on it then always
    // read (dark glass on the light wallpaper left white text at 1.2:1).
    readonly property bool darkGlass: Theme.dark
    readonly property color ink: darkGlass ? "#f4f5f9" : "#1a1b20"
    readonly property color wash: st.darkGlass ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.55)
    onText: qsTr("Click a part to hide it, or its outline to bring it back. The settings do the same, and pointing at a position shows where it goes.")
    offText: qsTr("While this is off, GNOME shows all of these. Settings are kept.")

    function toggle(key, title) {
        var was = !!v(key)
        if (Store.setValue(mid, part + key, !was) !== "") return
        Store.note(was ? qsTr("%1 hidden").arg(title) : qsTr("%1 shown").arg(title),
                   function() { return Store.setValue(mid, part + key, was) })
    }

    // One part of the desktop that Everbar can hide: solid while shown, a faint outline
    // while hidden. Pointed at, it gets an accent outline and says what a click does.
    component Part: Item {
        id: part
        property Item stage
        property string key
        property string title
        property real rad: 8
        objectName: "part-" + key
        readonly property bool shown: { stage.rev; return !!stage.v(key) }
        default property alias content: inner.data
        Item {
            id: inner
            anchors.fill: parent
            opacity: part.shown ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.fast } }
        }
        Rectangle {     // hidden: where it would be
            anchors.fill: parent
            radius: part.rad
            color: "transparent"
            border.width: 1.5
            border.color: Theme.alpha(part.stage.ink, 0.35)
            visible: !part.shown
        }
        Rectangle {     // pointed at
            anchors.fill: parent
            anchors.margins: -3
            radius: part.rad + 3
            color: "transparent"
            border.width: 2
            border.color: Theme.accentControl
            visible: hover.hovered && part.stage.works
        }
        HoverHandler { id: hover; cursorShape: part.stage.works ? Qt.PointingHandCursor : Qt.ArrowCursor }
        TapHandler { enabled: part.stage.works; onTapped: part.stage.toggle(part.key, part.title) }
        Loader {
            active: hover.hovered && part.stage.works
            sourceComponent: T.ToolTip {
                id: tip
                parent: part
                visible: true
                delay: 250
                text: part.shown ? qsTr("Hide %1").arg(part.title.toLowerCase()) : qsTr("Show %1").arg(part.title.toLowerCase())
                implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
                implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
                readonly property real by: part.stage.magnified     // the part is drawn this much larger, a tooltip never is
                x: (part.width - implicitWidth / by) / 2
                y: part.mapToItem(part.stage, 0, 0).y > 40 ? -(implicitHeight + 6) / by : part.height + 6 / by
                padding: 6
                leftPadding: 10
                rightPadding: 10
                contentItem: Text { text: tip.text; textFormat: Text.PlainText; font.family: Theme.fontFamily; font.pixelSize: Theme.captionSize; color: Theme.fg }
                background: Rectangle { radius: Theme.radiusControl; color: Theme.floating; border.width: Theme.hairline; border.color: Theme.glassEdge }
            }
        }
    }

    // ---- the panel
    Glass {
        id: panel
        backdrop: st.wallpaperItem
        visible: st.panelShown
        width: st.width
        height: st.ph
        y: st.panelAtBottom ? st.implicitHeight - height : 0
        r: 0
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
        darkScheme: st.darkGlass
    }
    Item {
        id: panelParts
        visible: st.panelShown
        width: st.width
        height: st.ph
        y: panel.y
        Part {
            stage: st; key: "activities-button"; title: qsTr("Activities button")
            x: 10; y: 6; width: 34; height: 18; rad: 9
            Rectangle { anchors.fill: parent; radius: 9; color: st.wash
                Row { anchors.centerIn: parent; spacing: 3
                      Repeater { model: 3; Rectangle { width: index === 0 ? 10 : 4; height: 4; radius: 2; color: st.ink } } } }
        }
        Part {
            id: clock
            stage: st; key: "clock-menu"; title: qsTr("Clock")
            width: 104; height: 20; y: 5; rad: 6
            x: st.clockAt === 1 ? st.width - width - 150 : st.clockAt === 2 ? 56 : (st.width - width) / 2
            Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
            Text { anchors.centerIn: parent; text: qsTr("Mon 14:32"); color: st.ink; font.family: Theme.fontFamily
                   font.pixelSize: 12; font.weight: Theme.semibold; font.features: { "tnum": 1 } }
        }
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 10
            height: parent.height
            spacing: 6
            Part {
                stage: st; key: "keyboard-layout"; title: qsTr("Keyboard layout")
                width: 24; height: 20; y: 5; rad: 5
                Text { anchors.centerIn: parent; text: "en"; color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Theme.semibold }
            }
            Part {
                stage: st; key: "quick-settings"; title: qsTr("Quick settings")
                width: 64; height: 20; y: 5; rad: 10
                Rectangle { anchors.fill: parent; radius: 10; color: st.wash }
                Row { anchors.centerIn: parent; spacing: 6
                      Icon { name: "wifi"; size: 12; color: st.ink }
                      Icon { name: "volume-2"; size: 12; color: st.ink }
                      Icon { name: "battery-full"; size: 12; color: st.ink } }
            }
            Part {
                stage: st; key: "power-icon"; title: qsTr("Power button")
                width: 22; height: 20; y: 5; rad: 10
                Icon { anchors.centerIn: parent; name: "power"; size: 12; color: st.ink }
            }
        }
    }

    // ---- the overview
    Item {
        id: overview
        width: st.width
        y: st.panelShown && !st.panelAtBottom ? st.ph : 0
        height: st.implicitHeight - (st.panelShown ? st.ph : 0)
        Part {
            stage: st; key: "search"; title: qsTr("Search")
            width: 200; height: 24; rad: 12
            x: (parent.width - width) / 2; y: 10
            Rectangle { anchors.fill: parent; radius: 12; color: st.wash
                Icon { x: 9; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 12; color: st.ink }
                Rectangle { x: 28; anchors.verticalCenter: parent.verticalCenter; width: 70; height: 4; radius: 2; color: Theme.alpha(st.ink, 0.4) } }
        }
        Part {
            stage: st; key: "workspace"; title: qsTr("Workspace thumbnails")
            width: 3 * 46 + 2 * 6 + 8; height: 34; rad: 6
            x: (parent.width - width) / 2; y: 42
            Row { anchors.centerIn: parent; spacing: 6
                  Repeater { model: 3
                      Rectangle { width: 46; height: 28; radius: 4; color: index === 0 ? Theme.alpha(st.ink, 0.28) : Theme.alpha(st.ink, 0.14)
                                  border.width: index === 0 ? 1.5 : 0; border.color: st.ink } } }
        }
        Rectangle {     // the workspace in the middle, with a window on it
            width: Math.min(360, parent.width * 0.42); height: Math.max(40, parent.height - 42 - 34 - 72)
            x: (parent.width - width) / 2; y: 84
            radius: 8
            color: Theme.alpha(st.ink, 0.10)
            border.width: Theme.hairline
            border.color: Theme.alpha(st.ink, 0.18)
            Rectangle { x: parent.width * 0.2; y: 8; width: parent.width * 0.6; height: parent.height - 16; radius: 5
                        color: st.darkGlass ? "#2b2f38" : "#fafbfc"; opacity: 0.9 }
        }
        Item {      // the dash at the bottom, with the Show Apps button at its end
            id: dashArea
            width: dashRow.width
            height: 40
            x: (parent.width - width) / 2
            y: parent.height - height - 8
            Row {
                id: dashRow
                spacing: 6
                Part {
                    stage: st; key: "dash"; title: qsTr("Dash")
                    width: 5 * 26 + 4 * 6 + 16; height: 40; rad: 12
                    Rectangle { anchors.fill: parent; radius: 12; color: st.wash }
                    Row { anchors.centerIn: parent; spacing: 6
                          Repeater { model: ["#5b8def", "#e8a33d", "#46a37a", "#9a6fdc", "#d9534f"]
                              Rectangle { required property string modelData; width: 26; height: 26; radius: 7; color: modelData
                                          Rectangle { anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: "#59ffffff" } } } }
                }
                Part {
                    stage: st; key: "show-apps-button"; title: qsTr("Show Apps button")
                    width: 40; height: 40; rad: 12
                    Rectangle { anchors.fill: parent; radius: 12; color: st.wash
                        Grid { anchors.centerIn: parent; columns: 3; spacing: 3
                               Repeater { model: 9; Rectangle { width: 4; height: 4; radius: 2; color: st.ink } } } }
                }
            }
        }
    }

    // ---- a notification and a volume pop-up, where they show up: while their setting is pointed at
    // or focused, or for a moment after it changes, so they don't cover the parts the rest of the time.
    readonly property string pointed: Store.pointedSetting
    property string flashKey: ""
    onBannerAtChanged: flash("notification-banner-position")
    readonly property int osdAt: Number(v("osd-position"))
    onOsdAtChanged: flash("osd-position")
    // Not while the page is being made: values arriving then are not changes.
    property bool settled: false
    Timer { running: true; interval: 1000; onTriggered: st.settled = true }
    function flash(k) { if (!settled) return; flashKey = k; flashTimer.restart() }
    Timer { id: flashTimer; interval: 2500; onTriggered: st.flashKey = "" }
    function showing(k) { return pointed === mid + ":" + part + k || flashKey === k }
    Rectangle {
        id: osd
        // 0 is GNOME's own place (bottom center); 1 to 9 go top, bottom, then middle, start to end.
        readonly property int at: st.osdAt
        readonly property int col: at === 0 ? 1 : (at - 1) % 3
        readonly property int line: at === 0 ? 2 : at <= 3 ? 0 : at <= 6 ? 2 : 1
        visible: opacity > 0
        opacity: st.showing("osd-position") ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.fast } }
        width: 132; height: 34; radius: 17
        x: col === 0 ? 14 : col === 1 ? (st.width - width) / 2 : st.width - width - 14
        y: line === 0 ? overview.y + 10 : line === 1 ? overview.y + (overview.height - height) / 2 : overview.y + overview.height - height - 56
        color: st.darkGlass ? Qt.rgba(0.14, 0.15, 0.18, 0.94) : Qt.rgba(1, 1, 1, 0.96)
        border.width: Theme.hairline
        border.color: Theme.alpha(st.ink, 0.18)
        Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
        Icon { x: 12; anchors.verticalCenter: parent.verticalCenter; name: "volume-2"; size: 14; color: st.ink }
        Rectangle { x: 36; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 50; height: 4; radius: 2
                    color: Theme.alpha(st.ink, 0.2)
                    Rectangle { width: parent.width * 0.6; height: parent.height; radius: 2; color: st.ink } }
    }
    Rectangle {
        id: banner
        visible: opacity > 0
        opacity: st.showing("notification-banner-position") ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.fast } }
        readonly property int col: st.bannerAt % 3
        readonly property bool low: st.bannerAt >= 3
        width: 168; height: 40; radius: 10
        x: col === 0 ? 14 : col === 1 ? (st.width - width) / 2 : st.width - width - 14
        y: low ? overview.y + overview.height - height - 56 : overview.y + 10
        color: st.darkGlass ? Qt.rgba(0.14, 0.15, 0.18, 0.94) : Qt.rgba(1, 1, 1, 0.96)
        border.width: Theme.hairline
        border.color: Theme.alpha(st.ink, 0.18)
        Behavior on x { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.base; easing.type: Easing.OutCubic } }
        Rectangle { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 22; height: 22; radius: 6; color: Theme.accentFill
                    Icon { anchors.centerIn: parent; name: "message-circle"; size: 12; color: Theme.onAccent } }
        Column { x: 38; anchors.verticalCenter: parent.verticalCenter; spacing: 4
                 Text { text: qsTr("Notification"); color: st.ink; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Theme.semibold }
                 Rectangle { width: 100; height: 4; radius: 2; color: Theme.alpha(st.ink, 0.35) } }
    }
}
