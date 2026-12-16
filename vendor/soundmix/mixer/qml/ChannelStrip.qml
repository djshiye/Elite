// SPDX-License-Identifier: Apache-2.0
// One channel of the mixer: an app (or the output device) with its fader.
import QtQuick
import QtQuick.Layouts

FocusScope {
    id: strip

    required property QtObject theme
    property string name: ""
    property string subtitle: ""
    property url iconSource: ""
    property bool isOutput: false
    property real volume: 0
    property real maximum: 1
    property bool muted: false
    property bool active: true
    property real peak: 0
    property bool meterVisible: false

    signal volumeRequested(real volume)
    signal muteRequested(bool muted)

    implicitWidth: theme.stripWidth
    activeFocusOnTab: true

    // For screen readers this is a slider from 0 to 100 (or 150) percent.
    // Qt reads the four properties below to answer what the value is.
    Accessible.role: Accessible.Slider
    Accessible.name: muted ? qsTr("%1, muted").arg(name) : name
    Accessible.description: qsTr("Up and Down change the volume. M mutes.")
    readonly property real value: Math.round(shown * 100)
    readonly property real from: 0
    readonly property real to: Math.round(maximum * 100)
    readonly property real stepSize: 5

    // While the user is changing the volume, show their value, not the
    // engine's echo: the echo of one step arrives while the next step is on
    // its way, and fast wheel steps would be lost.
    property real _local: volume
    readonly property bool _mine: fader.pressed || holdTimer.running
    readonly property real shown: _mine ? _local : volume
    onVolumeChanged: if (!_mine) _local = volume

    Timer { id: holdTimer; interval: 300 }

    function request(value) {
        _local = Math.min(Math.max(value, 0), maximum);
        holdTimer.restart();
        if (!sendTimer.running) {
            strip.volumeRequested(_local);
            sendTimer.start();
        } else {
            sendTimer.dirty = true;
        }
    }

    // At most one volume change every 30 ms reaches the engine.
    Timer {
        id: sendTimer
        interval: 30
        property bool dirty: false
        onTriggered: {
            if (dirty) {
                dirty = false;
                strip.volumeRequested(strip._local);
                restart();
            }
        }
    }

    Keys.onPressed: event => {
        const step = event.modifiers & Qt.ShiftModifier ? 0.01 : 0.05;
        switch (event.key) {
        case Qt.Key_Up: request(shown + step); break;
        case Qt.Key_Down: request(shown - step); break;
        case Qt.Key_PageUp: request(shown + 0.2); break;
        case Qt.Key_PageDown: request(shown - 0.2); break;
        case Qt.Key_Home: request(maximum); break;
        case Qt.Key_End: request(0); break;
        case Qt.Key_M:
        case Qt.Key_Space: strip.muteRequested(!muted); break;
        default: return;
        }
        event.accepted = true;
    }

    Rectangle {
        id: card
        anchors.fill: parent
        radius: strip.theme.radius
        color: strip.isOutput ? strip.theme.outputCard
             : hover.hovered ? strip.theme.cardHover : strip.theme.card
        border.width: strip.activeFocus ? 2 : 1
        border.color: strip.activeFocus ? strip.theme.accent : strip.theme.border
        Behavior on color { ColorAnimation { duration: strip.theme.quick } }

        HoverHandler { id: hover }
        TapHandler { onTapped: strip.forceActiveFocus() }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 4

            Item {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 48
                Layout.preferredHeight: 48
                opacity: strip.active ? 1 : 0.45
                Behavior on opacity { NumberAnimation { duration: strip.theme.smooth } }

                AppIcon {
                    anchors.fill: parent
                    visible: !strip.isOutput
                    source: strip.iconSource
                    appName: strip.name
                }
                Rectangle {
                    anchors.fill: parent
                    visible: strip.isOutput
                    radius: width / 2
                    color: strip.theme.accent
                    Glyph { anchors.centerIn: parent; width: 24; height: 24; name: "speakers"; color: "white" }
                }
            }

            // Name and what is playing. The block always has room for a name
            // on two lines ("Visual Studio Code"), so that long names stay
            // readable and the faders of all channels still line up.
            Item {
                Layout.fillWidth: true
                Layout.topMargin: 6
                Layout.preferredHeight: nameLine.height * 2 + subtitleLabel.height

                Text { id: nameLine; visible: false; text: "X"; font: nameLabel.font }

                Column {
                    width: parent.width
                    anchors.verticalCenter: parent.verticalCenter
                    Text {
                        id: nameLabel
                        width: parent.width
                        text: strip.name
                        color: strip.theme.text
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                    Text {
                        id: subtitleLabel
                        width: parent.width
                        // Keep the height even when there is no subtitle.
                        height: Math.max(implicitHeight, 16)
                        text: strip.active ? strip.subtitle : qsTr("Paused")
                        color: strip.theme.dim
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                    }
                }
            }

            Fader {
                id: fader
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.topMargin: 10
                Layout.bottomMargin: 6
                Layout.minimumHeight: 120
                theme: strip.theme
                value: strip.shown
                maximum: strip.maximum
                peak: strip.peak
                meterVisible: strip.meterVisible
                muted: strip.muted
                onMoved: value => { strip.forceActiveFocus(); strip.request(value); }
                onResetRequested: strip.request(1)
            }

            Text {
                Layout.fillWidth: true
                text: qsTr("%1%").arg(Math.round(strip.shown * 100))
                color: strip.muted ? strip.theme.dim : strip.theme.text
                font.pixelSize: 17
                font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter
            }

            Rectangle {
                id: muteButton
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 4
                Layout.preferredWidth: 44
                Layout.preferredHeight: 36
                radius: 18
                color: strip.muted ? strip.theme.danger
                     : muteHover.hovered ? strip.theme.track : "transparent"
                border.width: strip.muted ? 0 : 1
                border.color: strip.theme.track
                Behavior on color { ColorAnimation { duration: strip.theme.quick } }
                scale: muteTap.pressed ? 0.94 : 1
                Behavior on scale { NumberAnimation { duration: strip.theme.quick } }

                Accessible.role: Accessible.Button
                Accessible.name: strip.muted ? qsTr("Unmute %1").arg(strip.name) : qsTr("Mute %1").arg(strip.name)
                Accessible.onPressAction: strip.muteRequested(!strip.muted)

                Glyph {
                    anchors.centerIn: parent
                    width: 18; height: 18
                    name: strip.muted || strip.shown <= 0 ? "volume-muted"
                        : strip.shown < 0.5 ? "volume-low" : "volume-high"
                    color: strip.muted ? "white" : strip.theme.text
                }
                HoverHandler { id: muteHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { id: muteTap; onTapped: strip.muteRequested(!strip.muted) }
            }
        }
    }
}
