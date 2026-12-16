// SPDX-License-Identifier: Apache-2.0
// The SoundMix mixer window: a small mixing desk with one fader per app.
//
// `engine` is the only thing this window talks to (src/engine.rs, or
// MockEngine.qml for previews):
//
//   state        "connecting" · "connected" · "missing" · "outdated"
//   appsJson     JSON array with one record per app:
//                {key, name, icon, titles, volume, muted, active, streams}
//   outputJson   JSON object {description, volume, muted}, or "" if none
//   levels(json) signal, {"output": peak, "apps": {key: peak}}
//   setAppVolume(key, volume) · setAppMute(key, muted)
//   setOutputVolume(volume) · setOutputMute(muted)
//   watchLevels(enable) · retry()
//
// Only public Qt modules are used: QtQuick, QtQuick.Layouts and QtCore.
import QtCore
import QtQuick
import QtQuick.Layouts

Window {
    id: window

    required property QtObject engine
    property alias theme: theme

    width: 860
    height: 560
    minimumWidth: 420
    minimumHeight: 480
    visible: true
    title: qsTr("SoundMix")
    color: theme.window

    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true

    Theme { id: theme }

    Settings {
        id: settings
        category: "mixer"
        property bool boost: false
        property alias width: window.width
        property alias height: window.height
    }

    readonly property real maximum: settings.boost ? 1.5 : 1
    readonly property var output: engine.outputJson !== "" ? JSON.parse(engine.outputJson) : null
    readonly property bool connected: engine.state === "connected"
    property real outputPeak: 0
    property bool metersSeen: false

    ListModel { id: apps }

    function subtitleFor(record) {
        const titles = record.titles || [];
        if (titles.length === 1)
            return titles[0];
        return record.streams > 1 ? qsTr("%1 streams").arg(record.streams) : "";
    }

    // Keep the list in step with the engine without rebuilding it, so faders
    // never jump and channels animate in and out. The engine side sends the
    // apps in the order they should be shown.
    function syncApps() {
        let records = [];
        try {
            records = JSON.parse(engine.appsJson || "[]");
        } catch (error) {
            console.warn("SoundMix: bad app list from the engine:", error);
        }
        const wanted = new Set(records.map(r => r.key));
        for (let i = apps.count - 1; i >= 0; i--) {
            if (!wanted.has(apps.get(i).appKey))
                apps.remove(i);
        }
        records.forEach((r, position) => {
            const row = {
                appKey: r.key,
                appName: r.name || qsTr("Unknown app"),
                iconSource: r.icon || "",
                subtitle: subtitleFor(r),
                volume: Number(r.volume) || 0,
                muted: r.muted === true,
                active: r.active !== false,
            };
            let index = -1;
            for (let i = position; i < apps.count; i++) {
                if (apps.get(i).appKey === r.key) {
                    index = i;
                    break;
                }
            }
            if (index < 0) {
                apps.insert(position, Object.assign({peak: 0}, row));
            } else {
                if (index !== position)
                    apps.move(index, position, 1);
                apps.set(position, row);
            }
        });
    }

    // The engine does not repeat a level that stays the same, so levels from
    // before a pause (window hidden, engine gone) must not stay on screen.
    function resetLevels() {
        metersSeen = false;
        outputPeak = 0;
        for (let i = 0; i < apps.count; i++)
            apps.setProperty(i, "peak", 0);
    }

    function applyLevels(json) {
        let report;
        try {
            report = JSON.parse(json);
        } catch (error) {
            return;
        }
        metersSeen = true;
        // Only what changed is in the report; everything else keeps its level.
        if (typeof report.output === "number")
            outputPeak = report.output;
        const peaks = report.apps || {};
        for (let i = 0; i < apps.count; i++) {
            const peak = peaks[apps.get(i).appKey];
            if (typeof peak === "number")
                apps.setProperty(i, "peak", peak);
        }
    }

    Connections {
        target: window.engine
        function onAppsJsonChanged() { window.syncApps(); }
        function onLevels(json) { window.applyLevels(json); }
        function onStateChanged() {
            if (!window.connected)
                window.resetLevels();
            window.syncApps();
        }
    }

    // Meters only cost anything while the window is actually on screen.
    readonly property bool wantLevels: connected && visible && visibility !== Window.Minimized
    onWantLevelsChanged: {
        resetLevels();
        engine.watchLevels(wantLevels);
    }
    Component.onCompleted: {
        // The remembered size comes from a file anyone can edit. Never open
        // smaller than the layout can take.
        width = Math.max(width, minimumWidth);
        height = Math.max(height, minimumHeight);
        syncApps();
        engine.watchLevels(wantLevels);
    }
    onClosing: engine.watchLevels(false)

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 16

        // ---- Header ------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            ColumnLayout {
                spacing: 0
                Text {
                    text: qsTr("SoundMix")
                    color: theme.text
                    font.pixelSize: 22
                    font.weight: Font.Bold
                }
                Text {
                    color: theme.dim
                    font.pixelSize: 13
                    text: {
                        if (!window.connected)
                            return qsTr("Not connected");
                        let playing = 0;
                        for (let i = 0; i < apps.count; i++)
                            playing += apps.get(i).active ? 1 : 0;
                        return playing === 0 ? qsTr("Nothing is playing")
                             : playing === 1 ? qsTr("1 app is playing")
                             : qsTr("%1 apps are playing").arg(playing);
                    }
                }
            }

            Item { Layout.fillWidth: true }

            Toggle {
                theme: theme
                visible: window.connected
                text: qsTr("Allow up to 150%")
                checked: settings.boost
                onToggled: checked => settings.boost = checked
                Accessible.description: qsTr("Lets faders go above 100%. May distort the sound.")
            }
        }

        // ---- The desk ----------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12
            visible: window.connected

            ChannelStrip {
                id: outputStrip
                visible: window.output !== null
                Layout.fillHeight: true
                // Same height as the app channels, which make room for the
                // scroll bar when there are more than fit.
                Layout.bottomMargin: list.overflows ? 14 : 0
                theme: theme
                isOutput: true
                name: qsTr("Output")
                subtitle: window.output ? (window.output.description || "") : ""
                volume: window.output ? Number(window.output.volume) || 0 : 0
                muted: window.output ? window.output.muted === true : false
                maximum: window.maximum
                peak: window.outputPeak
                meterVisible: window.metersSeen
                onVolumeRequested: volume => window.engine.setOutputVolume(volume)
                onMuteRequested: muted => window.engine.setOutputMute(muted)
                KeyNavigation.right: list
            }

            Rectangle {
                visible: outputStrip.visible
                Layout.fillHeight: true
                Layout.topMargin: 24
                Layout.bottomMargin: 24
                Layout.preferredWidth: 1
                color: theme.track
            }

            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                orientation: ListView.Horizontal
                spacing: 12
                clip: true
                model: apps
                boundsBehavior: Flickable.StopAtBounds
                keyNavigationEnabled: true
                activeFocusOnTab: true
                highlightFollowsCurrentItem: true
                // Channels are built the moment they scroll into view, not
                // ahead of time in the background: Qt leaves channels that
                // were built in the background out of what a screen reader
                // is told when the machine is busy.
                cacheBuffer: 0
                readonly property bool overflows: contentWidth > width + 1

                delegate: ChannelStrip {
                    required property int index
                    required property string appKey
                    required property string appName
                    required property var model

                    height: ListView.view.height - (ListView.view.overflows ? 14 : 0)
                    theme: window.theme
                    name: appName
                    subtitle: model.subtitle
                    iconSource: model.iconSource
                    volume: model.volume
                    muted: model.muted
                    active: model.active
                    peak: model.peak
                    maximum: Math.max(window.maximum, model.volume > 1.001 ? 1.5 : 1)
                    meterVisible: window.metersSeen && model.active
                    focus: ListView.isCurrentItem
                    onActiveFocusChanged: if (activeFocus) ListView.view.currentIndex = index
                    onVolumeRequested: volume => window.engine.setAppVolume(appKey, volume)
                    onMuteRequested: muted => window.engine.setAppMute(appKey, muted)
                }

                // Scroll bar: shows where you are in a long row of apps and
                // can be dragged.
                Rectangle {
                    id: scrollTrack
                    visible: list.overflows
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 6
                    radius: 3
                    color: "transparent"

                    Rectangle {
                        id: scrollThumb
                        height: parent.height
                        radius: parent.radius
                        width: Math.max(32, list.visibleArea.widthRatio * scrollTrack.width)
                        color: theme.highContrast ? theme.text : theme.dim
                        opacity: scrollDrag.active || scrollHover.hovered ? 0.9 : 0.5
                        Behavior on opacity { NumberAnimation { duration: theme.quick } }

                        readonly property real travel: scrollTrack.width - width
                        readonly property real scrollable: list.contentWidth - list.width
                        Binding on x {
                            when: !scrollDrag.active
                            value: scrollThumb.scrollable > 0
                                ? (list.contentX - list.originX) / scrollThumb.scrollable * scrollThumb.travel : 0
                        }
                        onXChanged: {
                            if (scrollDrag.active && travel > 0)
                                list.contentX = list.originX + x / travel * scrollable;
                        }

                        HoverHandler { id: scrollHover }
                        DragHandler {
                            id: scrollDrag
                            yAxis.enabled: false
                            xAxis.minimum: 0
                            xAxis.maximum: scrollThumb.travel
                        }
                    }
                }

                add: Transition {
                    ParallelAnimation {
                        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: theme.smooth }
                        NumberAnimation { property: "scale"; from: 0.92; to: 1; duration: theme.smooth; easing.type: Easing.OutCubic }
                    }
                }
                remove: Transition {
                    ParallelAnimation {
                        NumberAnimation { property: "opacity"; to: 0; duration: theme.smooth }
                        NumberAnimation { property: "scale"; to: 0.92; duration: theme.smooth }
                    }
                }
                displaced: Transition {
                    NumberAnimation { properties: "x"; duration: theme.smooth; easing.type: Easing.OutCubic }
                }

                // Nothing playing
                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 32, 340)
                    spacing: 6
                    visible: apps.count === 0
                    Glyph {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredWidth: 56
                        Layout.preferredHeight: 56
                        Layout.bottomMargin: 8
                        name: "volume-low"
                        color: theme.track
                    }
                    Text {
                        Layout.fillWidth: true
                        text: qsTr("Nothing is playing")
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                        color: theme.text
                        font.pixelSize: 18
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                    }
                    Text {
                        Layout.fillWidth: true
                        text: qsTr("Apps show up here as soon as they make sound.")
                        color: theme.dim
                        font.pixelSize: 13
                        wrapMode: Text.WordWrap
                        horizontalAlignment: Text.AlignHCenter
                    }
                }
            }
        }

        // ---- Not connected -----------------------------------------------
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !window.connected

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width - 32, 420)
                spacing: 8

                // Three dots that take turns, while the engine is starting.
                Row {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.bottomMargin: 8
                    spacing: 8
                    visible: window.engine.state === "connecting"
                    Repeater {
                        model: 3
                        Rectangle {
                            id: dot
                            required property int index
                            width: 10
                            height: 10
                            radius: 5
                            color: theme.accent
                            opacity: 0.25
                            SequentialAnimation on opacity {
                                running: dot.visible
                                loops: Animation.Infinite
                                PauseAnimation { duration: dot.index * 160 }
                                NumberAnimation { to: 1; duration: 320; easing.type: Easing.OutCubic }
                                NumberAnimation { to: 0.25; duration: 320; easing.type: Easing.InCubic }
                                PauseAnimation { duration: (2 - dot.index) * 160 }
                            }
                        }
                    }
                }
                Glyph {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 56
                    Layout.preferredHeight: 56
                    Layout.bottomMargin: 8
                    visible: window.engine.state !== "connecting"
                    name: "volume-muted"
                    color: theme.track
                }
                Text {
                    Layout.fillWidth: true
                    color: theme.text
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    text: window.engine.state === "connecting" ? qsTr("Connecting to the SoundMix engine…")
                        : window.engine.state === "outdated" ? qsTr("SoundMix needs an update")
                        : qsTr("The SoundMix engine is not running")
                }
                Text {
                    Layout.fillWidth: true
                    color: theme.dim
                    font.pixelSize: 13
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: window.engine.state !== "connecting"
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    text: window.engine.state === "outdated"
                        ? qsTr("This window and the engine are different versions. Update SoundMix with your package manager, then try again.")
                        : qsTr("The engine is the small background service that talks to your sound system. It may have stopped, or it may not be installed.")
                }
                Rectangle {
                    id: retryButton
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 14
                    Layout.preferredWidth: retryLabel.implicitWidth + 44
                    Layout.preferredHeight: 40
                    visible: window.engine.state !== "connecting"
                    radius: 20
                    color: retryHover.hovered ? Qt.lighter(theme.accent, 1.12) : theme.accent
                    border.width: activeFocus ? 2 : 0
                    border.color: theme.text
                    scale: retryTap.pressed ? 0.96 : 1
                    activeFocusOnTab: true
                    Behavior on color { ColorAnimation { duration: theme.quick } }
                    Behavior on scale { NumberAnimation { duration: theme.quick } }

                    Accessible.role: Accessible.Button
                    Accessible.name: retryLabel.text
                    Accessible.onPressAction: window.engine.retry()
                    Keys.onReturnPressed: window.engine.retry()
                    Keys.onSpacePressed: window.engine.retry()

                    Text {
                        id: retryLabel
                        anchors.centerIn: parent
                        text: qsTr("Try Again")
                        color: "white"
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                    }
                    HoverHandler { id: retryHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { id: retryTap; onTapped: window.engine.retry() }
                }
            }
        }

        // ---- Hint --------------------------------------------------------
        Text {
            Layout.fillWidth: true
            visible: window.connected && apps.count > 0
            text: qsTr("Scroll or drag a fader · double-click for 100% · ↑ ↓ adjust · M mutes")
            color: theme.dim
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
        }
    }
}
