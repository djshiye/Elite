import QtQuick

// Wheelguard preview: one made-up scroll, run through Wheelguard's own filter rules with the
// settings on this page (direction lock, look-ahead, hold, speed). Ticks that reach the app
// are filled; stray ticks it drops are hollow. Change a setting and the outcome redraws.
StageFrame {
    id: st
    Accessible.name: qsTr("Diagram of one scroll through Wheelguard’s filter")
    implicitHeight: 212 + barLen - 26
    showWallpaper: false
    readonly property int rev: Store.revision
    function v(k) { rev; return Store.value("wheelguard", k) }
    moduleId: "wheelguard"
    settingOff: !v("enabled")
    readonly property bool on: running && !!v("enabled")
    readonly property real lock: Number(v("lock_ms"))
    readonly property real pre: Number(v("pre_ms"))
    readonly property real hold: Number(v("hold_ms"))
    readonly property real speed: Math.max(0.5, Math.min(2.2, Number(v("scroll_speed")) / 100))
    onText: qsTr("One scroll down that turns back up, as Wheelguard sees it with these settings. Filled ticks reach the app; hollow ones are stray ticks it drops.")
    offText: qsTr("Scroll protection is off, so every tick reaches the app, stray ones too.")

    // A scroll down with two stray "up" ticks from a worn wheel, then a real turn upward.
    readonly property var input: [[0, 1], [70, 1], [140, 1], [210, 1], [250, -1], [280, 1], [400, -1], [425, 1],
                                  [700, -1], [760, -1], [820, -1]]
    // Wheelguard's rules (wheelguard/core.py, WheelFilter), applied to the ticks above.
    readonly property var outcome: {
        var out = [], lockDir = 0, lastT = 0, held = null
        function flush(now) {
            if (held && now >= held.t + hold) { out[held.i] = "held"; lockDir = held.s; lastT = held.t; held = null }
        }
        for (var i = 0; i < input.length; i++) {
            var t = input[i][0], s = input[i][1]
            if (!on) { out[i] = "pass"; continue }
            flush(t)
            if (lockDir === 0 || t - lastT >= lock) {
                if (held) { out[held.i] = held.s === s ? "held" : "bounce"; held = null }
                lockDir = s; lastT = t; out[i] = "sent"; continue
            }
            if (s === lockDir) {
                if (held) { out[held.i] = "bounce"; held = null }
                lastT = t; out[i] = "sent"; continue
            }
            if (held) { out[held.i] = "held"; held = null; lockDir = s; lastT = t; out[i] = "sent"; continue }
            if (t - lastT < pre) { out[i] = "soon"; continue }
            held = { i: i, t: t, s: s }; out[i] = "hold"
        }
        if (held) out[held.i] = "held"
        return out
    }
    // The first lock window, from the first tick to the lock's end after the last tick it kept.
    readonly property real lockEnd: {
        var last = 0
        for (var i = 0; i < input.length && input[i][0] < 600; i++)
            if (input[i][1] === 1 && (outcome[i] === "sent")) last = input[i][0]
        return last + lock
    }
    readonly property real span: Math.max(1000, lockEnd + 120)
    readonly property real x0: 28
    readonly property real x1: width - 28
    function tx(ms) { return x0 + (x1 - x0) * ms / span }
    readonly property real base: 92
    readonly property real barLen: 26 * speed

    Rectangle { anchors.fill: parent; color: Theme.card }

    // Direction lock
    Rectangle {
        visible: st.on
        x: st.tx(0) - 6
        width: st.tx(st.lockEnd) - x
        y: 26
        height: st.base + 3 + st.barLen + 6 - y
        radius: 6
        color: Theme.alpha(Theme.accentBase, Theme.dark ? 0.13 : 0.08)
    }
    Label {
        visible: st.on
        x: st.tx(0)
        y: 30
        role: "caption"
        color: Theme.accentText
        strong: true
        tabular: true
        text: qsTr("Direction lock · %1 ms").arg(Math.round(st.lock))
    }
    // Look-ahead after the tick at 210 ms, where the first stray tick lands: a bracket under the
    // ticks, opening upward, with its length in words beneath.
    Item {
        id: lookAhead
        visible: st.on && st.pre > 0
        x: st.tx(210)
        y: st.base + 3 + st.barLen + 12
        width: Math.max(6, st.tx(210 + st.pre) - st.tx(210))
        height: 7
        Rectangle { y: parent.height - 1.5; width: parent.width; height: 1.5; color: Theme.fgDim }
        Rectangle { width: 1.5; height: parent.height; color: Theme.fgDim }
        Rectangle { x: parent.width - 1.5; width: 1.5; height: parent.height; color: Theme.fgDim }
    }
    Label {
        visible: lookAhead.visible
        x: lookAhead.x
        y: lookAhead.y + lookAhead.height + 4
        role: "caption"
        dim: true
        text: qsTr("Look-ahead · %1 ms").arg(Math.round(st.pre))
    }

    // The baseline: time runs left to right; down ticks hang below, up ticks rise above.
    Rectangle { x: st.x0 - 8; y: st.base; width: st.x1 - st.x0 + 16; height: 1; color: Theme.divider }
    Repeater {
        model: st.input.length
        Item {
            id: tick
            required property int index
            readonly property real t: st.input[index][0]
            readonly property int dir: st.input[index][1]
            readonly property string kind: st.outcome[index] || "sent"
            readonly property bool dropped: kind === "soon" || kind === "bounce"
            x: st.tx(t) - 4
            y: dir > 0 ? st.base + 3 : st.base - 3 - st.barLen
            width: 8
            height: st.barLen
            Rectangle {
                anchors.fill: parent
                radius: 4
                color: tick.dropped ? "transparent" : (tick.kind === "pass" ? Theme.fgDim : Theme.accentControl)
                border.width: tick.dropped ? 1.5 : 0
                border.color: Theme.danger
            }
            Icon {
                visible: tick.dropped
                name: "x"
                size: 12
                weight: 2.6
                color: Theme.danger
                anchors.horizontalCenter: parent.horizontalCenter
                y: tick.dir > 0 ? parent.height + 3 : -15
            }
            // A turn that waited for a second tick: the hold, as a bracket opening toward the tick
            Item {
                visible: tick.kind === "held" && st.on && tick.dir < 0
                x: 4
                y: -15
                width: Math.max(6, st.tx(tick.t + st.hold) - st.tx(tick.t))
                height: 7
                Rectangle { width: parent.width; height: 1.5; color: Theme.accentControl }
                Rectangle { width: 1.5; height: parent.height; color: Theme.accentControl }
                Rectangle { x: parent.width - 1.5; width: 1.5; height: parent.height; color: Theme.accentControl }
            }
        }
    }
    Label {
        visible: st.on
        readonly property real held: { for (var i = 0; i < st.outcome.length; i++) if (st.outcome[i] === "held" && st.input[i][1] < 0) return st.input[i][0]; return -1 }
        x: held >= 0 ? st.tx(held) - 4 : 0
        y: st.base - 3 - st.barLen - 15 - 4 - height
        role: "caption"
        dim: true
        tabular: true
        text: held >= 0 ? qsTr("Hold · %1 ms").arg(Math.round(st.hold)) : ""
    }

    // Time axis
    Repeater {
        model: [0, 500, 1000, 1500, 2000]
        Label {
            required property int modelData
            visible: modelData <= st.span
            x: st.tx(modelData) - (modelData === 0 ? 2 : implicitWidth / 2)
            y: st.implicitHeight - 26
            role: "caption"
            dim: true
            tabular: true
            text: modelData === 0 ? "0" : (modelData % 1000 === 0 ? (modelData / 1000) + " s" : modelData + " ms")
        }
    }
}
