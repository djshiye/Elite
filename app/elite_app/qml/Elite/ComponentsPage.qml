import QtQuick
import QtQuick.Templates as T

// The design system, live: every control in every state, the type ramp, spacing and radii,
// the nine module icons and the nine GNOME accents with the shades Elite derives from each.
// Hover, pressed and focus are pinned with showState so they can be seen side by side.
Page {
    id: cp
    title: qsTr("Components")
    subtitle: Theme.dark ? qsTr("Every control and state, in the dark look.") : qsTr("Every control and state, in the light look.")
    toolbarTitle: qsTr("Components")

    function spec(mid, key) {
        var rows = Store.rows(mid)
        for (var i = 0; i < rows.length; i++) if (rows[i].key === key) return rows[i]
        return null
    }
    function hex(c) { var x = Qt.color(c); function h(v) { var s = Math.round(v * 255).toString(16); return s.length < 2 ? "0" + s : s }
                      return ("#" + h(x.r) + h(x.g) + h(x.b)).toUpperCase() }

    // A block: a heading over a card holding a flow of examples.
    component Block: Column {
        property string heading
        property string note: ""
        default property alias body: inner.data
        width: parent ? parent.width : 800
        spacing: Theme.s2
        Label { text: heading; role: "headline"; x: Theme.s1; Accessible.role: Accessible.Heading }
        Label { visible: note !== ""; text: note; dim: true; role: "caption"; x: Theme.s1; width: parent.width - Theme.s2 }
        Card {
            width: parent.width
            height: inner.implicitHeight + 2 * Theme.s5
            Column { id: inner; x: Theme.s5; y: Theme.s5; width: parent.width - 2 * Theme.s5; spacing: Theme.s5 }
        }
    }
    // One example with its caption underneath.
    component Cell: Column {
        property string caption
        default property alias content: holder.data
        spacing: Theme.s2
        Item { id: holder; implicitWidth: childrenRect.width; implicitHeight: childrenRect.height; width: implicitWidth; height: implicitHeight }
        Label { text: caption; role: "caption"; dim: true; wrapMode: Text.NoWrap }
    }
    component Line: Flow { width: parent ? parent.width : 800; spacing: Theme.s6 }

    // ---- buttons ----------------------------------------------------------------------------------
    Block {
        heading: qsTr("Buttons")
        note: qsTr("One primary action per view. Plain buttons for quiet actions; destructive only to confirm.")
        Repeater {
            model: [["primary", qsTr("Update now")], ["secondary", qsTr("Details")], ["plain", qsTr("Saved copies")], ["destructive", qsTr("Reset")]]
            Line {
                required property var modelData
                Cell { caption: modelData[0]; Button { kind: modelData[0]; text: modelData[1] } }
                Cell { caption: qsTr("hover"); Button { kind: modelData[0]; text: modelData[1]; showState: "hover" } }
                Cell { caption: qsTr("pressed"); Button { kind: modelData[0]; text: modelData[1]; showState: "pressed" } }
                Cell { caption: qsTr("focus"); Button { kind: modelData[0]; text: modelData[1]; showState: "focus" } }
                Cell { caption: qsTr("busy"); Button { kind: modelData[0]; text: modelData[1]; busy: true } }
                Cell { caption: qsTr("disabled"); Button { kind: modelData[0]; text: modelData[1]; enabled: false } }
            }
        }
        Line {
            Cell { caption: qsTr("icon"); IconButton { iconName: "ellipsis"; bordered: true; text: qsTr("More") } }
            Cell { caption: qsTr("hover"); IconButton { iconName: "ellipsis"; bordered: true; text: qsTr("More"); showState: "hover" } }
            Cell { caption: qsTr("focus"); IconButton { iconName: "ellipsis"; bordered: true; text: qsTr("More"); showState: "focus" } }
            Cell { caption: qsTr("quiet"); IconButton { iconName: "rotate-ccw"; text: qsTr("Back to default") } }
            Cell { caption: qsTr("round"); IconButton { iconName: "x"; round: true; text: qsTr("Close") } }
            Cell { caption: qsTr("with icon"); Button { iconName: "refresh-cw"; text: qsTr("Try again") } }
            Cell { caption: qsTr("trailing icon"); Button { iconName: "external-link"; trailingIcon: true; text: qsTr("Open settings window") } }
        }
    }

    // ---- switches and choices -----------------------------------------------------------------------
    Block {
        heading: qsTr("Switches and choices")
        note: qsTr("Switches act at once. Up to four short choices sit side by side; more go in a menu.")
        Line {
            Cell { caption: qsTr("off"); Switch { checked: false; accessibleName: "Off" } }
            Cell { caption: qsTr("on"); Switch { checked: true; accessibleName: "On" } }
            Cell { caption: qsTr("hover"); Switch { checked: true; showState: "hover"; accessibleName: "Hover" } }
            Cell { caption: qsTr("pressed"); Switch { checked: false; showState: "pressed"; accessibleName: "Pressed" } }
            Cell { caption: qsTr("focus"); Switch { checked: true; showState: "focus"; accessibleName: "Focus" } }
            Cell { caption: qsTr("busy"); Switch { checked: true; busy: true; accessibleName: "Busy" } }
            Cell { caption: qsTr("disabled"); Switch { checked: true; enabled: false; accessibleName: "Disabled on" } }
            Cell { caption: qsTr("disabled"); Switch { checked: false; enabled: false; accessibleName: "Disabled off" } }
        }
        Line {
            Cell { caption: qsTr("two choices"); Segmented { model: [["l", qsTr("Light")], ["d", qsTr("Dark")]]; current: "d" } }
            Cell { caption: qsTr("three"); Segmented { model: [["l", qsTr("Left")], ["c", qsTr("Center")], ["r", qsTr("Right")]]; current: "r" } }
            Cell { caption: qsTr("four"); Segmented { model: [["t", qsTr("Top")], ["b", qsTr("Bottom")], ["l", qsTr("Left")], ["r", qsTr("Right")]]; current: "b" } }
            Cell { caption: qsTr("disabled"); Segmented { enabled: false; model: [["a", qsTr("On")], ["b", qsTr("Off")]]; current: "a" } }
        }
        Line {
            Cell { caption: qsTr("menu"); DropDown { choices: [["a", qsTr("All windows")], ["f", qsTr("Focused windows")], ["m", qsTr("Maximized windows")]]; current: "a" } }
            Cell { caption: qsTr("colour"); ColorWell { value: "#8fa8c8" } }
            Cell { caption: qsTr("key caps"); Row { spacing: Theme.s1; Keycap { text: "Super" } Keycap { text: "Shift" } Keycap { text: "V" } } }
        }
    }

    // ---- numbers -------------------------------------------------------------------------------------
    Block {
        heading: qsTr("Numbers")
        note: qsTr("Sliders for what you judge by feel, with a tick at Elite’s default. Steppers for counts and positions.")
        Line {
            Cell { caption: qsTr("slider, at the default"); Slider { width: 300; from: 0; to: 1; value: 0.4; defaultValue: 0.4; format: function(v) { return Math.round(v * 100) + "%" } } }
            Cell { caption: qsTr("slider, changed"); Slider { width: 300; from: 0; to: 1; value: 0.7; defaultValue: 0.4; format: function(v) { return Math.round(v * 100) + "%" } } }
            Cell { caption: qsTr("disabled"); Slider { width: 300; enabled: false; from: 0; to: 1; value: 0.25; format: function(v) { return Math.round(v * 100) + "%" } } }
        }
        Line {
            Cell { caption: qsTr("stepper"); Stepper { from: 0; to: 20; value: 3 } }
            Cell { caption: qsTr("with a unit"); Stepper { from: 0; to: 64; value: 32; unit: "px" } }
            Cell { caption: qsTr("a value with a name"); Stepper { from: 0; to: 64; value: 0; unit: "px"; special: ({ "0": qsTr("Default") }) } }
            Cell { caption: qsTr("disabled"); Stepper { from: 0; to: 20; value: 3; enabled: false } }
        }
    }

    // ---- text ----------------------------------------------------------------------------------------
    Block {
        heading: qsTr("Text and lists")
        Line {
            Cell { caption: qsTr("search, empty"); SearchField { width: 248; onChrome: false; placeholderText: qsTr("Search settings") } }
            Cell { caption: qsTr("search, typed"); SearchField { width: 248; onChrome: false; placeholderText: qsTr("Search settings"); text: "opacity" } }
            Cell { caption: qsTr("command"); CommandBox { width: 360; command: "sudo pacman -Syu" } }
        }
        Line {
            Cell { caption: qsTr("shortcuts"); ListEditor { width: 360; shortcuts: true; values: ["<Super><Shift>v"] } }
            Cell { caption: qsTr("text list"); ListEditor { width: 360; values: ["places-menu@gnome-shell-extensions"] } }
        }
    }

    // ---- rows ----------------------------------------------------------------------------------------
    Block {
        heading: qsTr("Setting rows")
        note: qsTr("A changed setting shows a dot, Elite’s default under its name, and a way back.")
        Item {
            width: parent.width + 2 * Theme.s5
            x: -Theme.s5
            height: rowsCol.implicitHeight - 2 * Theme.s3
            Column {
                id: rowsCol
                y: -Theme.s3
                width: parent.width
                SettingRow { moduleId: "fedora-glass"; spec: cp.spec("fedora-glass", "frost") }
                SettingRow { moduleId: "dash-to-panel"; spec: cp.spec("dash-to-panel", "panel-positions") }
                SettingRow { moduleId: "trayicons"; spec: cp.spec("trayicons", "show-tooltips") }
                SettingRow { moduleId: "clipperino"; spec: cp.spec("clipperino", "expire-days"); last: true }
            }
        }
    }

    // ---- status ----------------------------------------------------------------------------------------
    Block {
        heading: qsTr("Status")
        note: qsTr("Words first, with a glyph, so colour is never the only signal. Colour only when something needs you.")
        Line {
            Repeater {
                model: ["on", "off", "error", "outdated", "needs-relogin", "not-installed", "own-copy"]
                Cell { required property string modelData; caption: modelData; StatusLine { status: modelData } }
            }
        }
        Line {
            Cell { caption: qsTr("working"); ProgressBar { width: 240; indeterminate: true } }
            Cell { caption: qsTr("progress"); ProgressBar { width: 240; value: 0.62 } }
            Cell { caption: qsTr("spinner"); Spinner { size: 20 } }
        }
        AttentionCard {
            tone: "danger"
            title: qsTr("Tray Icons stopped working")
            body: qsTr("It ran into an error. Try again turns it off and back on.")
            Button { text: qsTr("Try again"); iconName: "refresh-cw" }
            Button { kind: "plain"; text: qsTr("Copy error"); iconName: "copy" }
        }
        AttentionCard {
            tone: "warning"
            iconName: "log-out"
            title: qsTr("Log out to finish loading Deja Window")
            body: qsTr("GNOME finishes loading it the next time you log in.")
        }
        AttentionCard {
            tone: "info"
            title: qsTr("Elite took over 5 extensions you already had")
            body: qsTr("Your settings came along. You can put any of them back.")
            Button { text: qsTr("Details") }
        }
    }

    // ---- module icons --------------------------------------------------------------------------------
    Block {
        heading: qsTr("Module icons")
        note: qsTr("One family: a coloured tile with a white glyph, drawn on the same 24-unit grid. Grey when off.")
        Line {
            Repeater {
                model: Store.modules
                Cell {
                    required property var modelData
                    caption: modelData.name
                    Row {
                        spacing: Theme.s3
                        ModuleIcon { module: modelData; size: 48; anchors.verticalCenter: parent.verticalCenter }
                        ModuleIcon { module: modelData; size: 32; anchors.verticalCenter: parent.verticalCenter }
                        ModuleIcon { module: modelData; size: 20; anchors.verticalCenter: parent.verticalCenter }
                        ModuleIcon { module: modelData; size: 32; muted: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }
    }

    // ---- accents ----------------------------------------------------------------------------------------
    Block {
        heading: qsTr("Accent colours")
        note: qsTr("Elite follows the GNOME accent. Each one is turned into a fill with its label, text, a control edge and a focus ring, each checked for contrast on this look’s surfaces.")
        Column {
            width: parent.width
            spacing: Theme.s2
            Row {
                spacing: Theme.s4
                Repeater {
                    model: [[qsTr("Accent"), 96], [qsTr("Fill and label"), 150], [qsTr("Text on a card"), 150], [qsTr("Control edge"), 130], [qsTr("Focus ring"), 130]]
                    Label { required property var modelData; width: modelData[1]; text: modelData[0]; role: "caption"; strong: true; dim: true }
                }
            }
            Repeater {
                model: ["blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "slate"]
                Row {
                    id: accRow
                    required property string modelData
                    readonly property var pk: { Theme.dark; Theme.card; return Theme.accentPack(modelData) }
                    spacing: Theme.s4
                    height: 40
                    Row {
                        width: 96; spacing: Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle { width: 20; height: 20; radius: 10; color: accRow.pk.base; anchors.verticalCenter: parent.verticalCenter }
                        Label { text: accRow.modelData.charAt(0).toUpperCase() + accRow.modelData.slice(1); anchors.verticalCenter: parent.verticalCenter }
                    }
                    Rectangle {
                        width: 150; height: 32; radius: Theme.radiusControl
                        color: accRow.pk.fill
                        anchors.verticalCenter: parent.verticalCenter
                        Text { anchors.centerIn: parent; text: qsTr("Update  %1:1").arg(accRow.pk.rOn.toFixed(1)); color: accRow.pk.on
                               font.family: Theme.fontFamily; font.pixelSize: Theme.bodySize; font.weight: Theme.semibold; font.features: { "tnum": 1 } }
                    }
                    Label { width: 150; text: qsTr("See updates  %1:1").arg(accRow.pk.rText.toFixed(1)); color: accRow.pk.text; strong: true; tabular: true
                            anchors.verticalCenter: parent.verticalCenter }
                    Row {
                        width: 130; spacing: Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle { width: 36; height: 20; radius: 10; color: "transparent"; border.width: 2; border.color: accRow.pk.control; anchors.verticalCenter: parent.verticalCenter }
                        Label { text: accRow.pk.rControl.toFixed(1) + ":1"; role: "caption"; dim: true; tabular: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                    Row {
                        width: 130; spacing: Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle { width: 36; height: 20; radius: 6; color: "transparent"; border.width: 2; border.color: accRow.pk.ring; anchors.verticalCenter: parent.verticalCenter }
                        Label { text: accRow.pk.rRing.toFixed(1) + ":1"; role: "caption"; dim: true; tabular: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
        }
    }

    // ---- type, spacing, radii ---------------------------------------------------------------------------
    Block {
        heading: qsTr("Type")
        note: qsTr("One family, five sizes, three weights. Sizes follow GNOME’s text scaling; numbers that change use tabular figures.")
        Repeater {
            model: [["large", qsTr("Large title"), "28 / 35 · Bold"], ["title", qsTr("Title"), "22 / 28 · Bold"],
                    ["headline", qsTr("Headline"), "17 / 22 · Semibold"], ["body", qsTr("Body, the text of every row"), "14 / 20 · Regular"],
                    ["caption", qsTr("Caption, under a setting’s name"), "12 / 16 · Regular"]]
            Row {
                required property var modelData
                spacing: Theme.s4
                Label { width: 140; text: modelData[2]; role: "caption"; dim: true; tabular: true; anchors.baseline: sample.baseline }
                Label { id: sample; text: modelData[1]; role: modelData[0] }
            }
        }
    }
    Block {
        heading: qsTr("Spacing and corners")
        note: qsTr("Everything sits on a 4 px grid. Corners are concentric: a control inside a card is the card’s radius minus the padding between them.")
        Line {
            Repeater {
                model: [4, 8, 12, 16, 20, 24, 32, 40, 48]
                Cell {
                    required property int modelData
                    caption: modelData + " px"
                    Rectangle { width: modelData; height: 48; radius: 2; color: Theme.selectionWash; border.width: 1; border.color: Theme.accentControl }
                }
            }
        }
        Line {
            Repeater {
                model: [[qsTr("control"), Theme.radiusControl], [qsTr("card"), Theme.radiusCard], [qsTr("sheet"), Theme.radiusSheet], [qsTr("window"), Theme.windowRadius]]
                Cell {
                    required property var modelData
                    caption: modelData[0] + " · " + modelData[1] + " px"
                    Rectangle { width: 96; height: 64; radius: modelData[1]; color: "transparent"; border.width: 2; border.color: Theme.fgDim }
                }
            }
        }
    }
}
