import QtQuick
import QtQuick.Templates as T

// One setting: its name and what it does on the left, its control on the right.
// A setting that differs from Elite's default shows a dot and a reset arrow.
// When the text and the control don't fit side by side (narrow window, large text),
// the control moves under the text instead of anything being cut off.
Item {
    id: row
    property string moduleId
    property var spec                         // a row from the module data
    property bool last: false
    property bool highlighted: false          // search hit, flashes once
    property string query: ""
    property string context: ""               // search results: the group the setting lives in
    readonly property int rev: Store.revision
    readonly property var v: { rev; return Store.value(moduleId, spec.key) }
    readonly property bool changed: { rev; return Store.isChanged(moduleId, spec.key) }
    readonly property string kind: spec.kind
    readonly property real gap: Theme.s4
    readonly property real textMin: Math.min(260 * Theme.textScale, width * 0.45)
    // The control's own size, never the size it was stretched to (that would feed back into "stacked").
    readonly property real controlW: controlLoader.item ? controlLoader.item.implicitWidth : 0
    readonly property real controlH: controlLoader.item ? controlLoader.item.implicitHeight : 0
    readonly property bool stacked: controlW + resetSlot.width + textMin + 2 * Theme.s4 + gap > width
                                    || kind === "strv"
    width: parent ? parent.width : 400
    implicitHeight: stacked
        ? textCol.implicitHeight + Theme.s2 + controlH + 2 * Theme.s3 + 4
        : Math.max(textCol.implicitHeight, controlH) + 2 * Theme.s3 + 4
    height: implicitHeight
    Accessible.role: Accessible.Grouping
    Accessible.name: spec.title
    Accessible.description: changed ? qsTr("Changed from Elite’s default") : ""

    function fmt(x) { return Store.fmt(spec, x) }
    function defaultText() {
        var d = spec["default"]
        if (kind === "bool") return d ? qsTr("On") : qsTr("Off")
        if (kind === "choice") {
            for (var i = 0; i < spec.choices.length; i++) if (spec.choices[i][0] === d) return spec.choices[i][1]
        }
        if (kind === "strv") return d && d.length ? Store.plural(qsTr("%n item(s)", "", d.length), d.length) : qsTr("empty")
        return fmt(d)
    }

    Rectangle {
        id: flash
        anchors.fill: parent
        anchors.margins: 2
        radius: Theme.radiusControl
        color: Theme.selectionWash
        opacity: row.highlighted ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.slow } }
    }

    // Changed from the default: a dot in the accent, beside the name.
    Rectangle {
        visible: row.changed
        x: 6
        y: textCol.y + (Theme.lineHeight(Theme.bodySize) - 6) / 2
        width: 6
        height: 6
        radius: 3
        color: Theme.accentControl
    }

    Column {
        id: textCol
        x: Theme.s4
        y: row.stacked ? Theme.s3 + 2 : Math.round((row.height - height) / 2)
        width: row.stacked ? row.width - 2 * Theme.s4
                           : row.width - 2 * Theme.s4 - row.controlW - resetSlot.width - row.gap
        spacing: 2
        Label {
            width: parent.width
            visible: row.context !== ""
            text: row.context
            role: "caption"
            dim: true
            Accessible.ignored: true
        }
        Label {
            width: parent.width
            text: row.spec.title
            Accessible.ignored: true
        }
        Label {
            width: parent.width
            visible: text !== ""
            text: row.spec.subtitle || ""
            role: "caption"
            dim: true
            Accessible.ignored: true
        }
        Label {
            width: parent.width
            visible: row.changed && row.kind !== "bool"
            text: qsTr("Elite default: %1").arg(row.defaultText())
            role: "caption"
            dim: true
            Accessible.ignored: true
        }
    }

    Item {
        id: resetSlot
        width: row.changed ? 32 : 0
        height: 32
        x: row.stacked ? row.width - Theme.s4 - width : controlLoader.x - width - Theme.s1
        y: row.stacked ? textCol.y - 4 : (row.height - height) / 2
        IconButton {
            anchors.fill: parent
            visible: row.changed
            iconName: "rotate-ccw"
            iconSize: 15
            text: qsTr("Reset %1 to Elite’s default (%2)").arg(row.spec.title).arg(row.defaultText())
            tip: qsTr("Back to Elite’s default: %1").arg(row.defaultText())
            onClicked: Store.reset(row.moduleId, row.spec.key)
        }
    }

    Loader {
        id: controlLoader
        x: row.stacked ? Theme.s4 : row.width - Theme.s4 - row.controlW
        y: row.stacked ? textCol.y + textCol.height + Theme.s2 : Math.round((row.height - row.controlH) / 2)
        // Stretch only when stacked; otherwise the control keeps its own width.
        width: row.stacked && (row.kind === "double" || row.kind === "int" && row.intSlider() || row.kind === "strv")
               ? row.width - 2 * Theme.s4 : row.controlW
        height: row.controlH
        sourceComponent: {
            switch (row.kind) {
            case "bool": return boolC
            case "choice": return row.spec.choices.length <= 4 && row.choiceLength() <= 30 ? segC : dropC
            case "int": return row.intSlider() ? sliderC : stepC
            case "double": return sliderC
            case "color": return colorC
            case "string": return row.spec.items ? pickC : textC
            case "strv": return listC
            default: return variantC
            }
        }
    }
    // A slider for a range you judge by feel; a stepper for counts, positions and huge ranges.
    function intSlider() {
        var span = spec.max - spec.min
        if (span > 2000 || span <= 12) return false
        if (!spec.unit && !spec.percent && span <= 32) return false
        return true
    }
    function choiceLength() {
        var n = 0
        for (var i = 0; i < spec.choices.length; i++) n += spec.choices[i][1].length
        return n
    }

    Component {
        id: boolC
        Switch {
            checked: !!row.v
            accessibleName: row.spec.title
            onToggled: Store.setValue(row.moduleId, row.spec.key, checked)
        }
    }
    Component {
        id: segC
        Segmented {
            model: row.spec.choices
            current: row.v
            accessibleName: row.spec.title
            onActivated: function(value) { Store.setValue(row.moduleId, row.spec.key, value) }
        }
    }
    Component {
        id: dropC
        DropDown {
            choices: row.spec.choices
            current: row.v
            accessibleName: row.spec.title
            onPicked: function(value) { Store.setValue(row.moduleId, row.spec.key, value) }
        }
    }
    Component {
        id: stepC
        Stepper {
            from: Math.max(row.spec.min, -999999)
            to: Math.min(row.spec.max, 999999)
            value: Math.round(row.v)
            unit: row.spec.unit || ""
            special: row.spec.special || null
            accessibleName: row.spec.title
            onValueModified: Store.setValue(row.moduleId, row.spec.key, value)
        }
    }
    Component {
        id: sliderC
        Slider {
            property bool isSlider: true
            implicitWidth: 300 * Math.min(1.2, Theme.textScale)
            from: row.spec.min
            to: row.spec.max
            stepSize: row.spec.step || (row.kind === "int" ? 1 : 0.01)
            value: Number(row.v)
            defaultValue: row.spec["default"]
            accessibleName: row.spec.title
            format: function(x) { return row.fmt(x) }
            onMoved: function(x) { Store.setValue(row.moduleId, row.spec.key, row.kind === "int" ? Math.round(x) : x) }
        }
    }
    Component {
        id: colorC
        ColorWell {
            value: row.v
            accessibleName: row.spec.title
            onPicked: function(c) { Store.setValue(row.moduleId, row.spec.key, String(c)) }
        }
    }
    Component {
        id: textC
        T.TextField {
            id: tf
            implicitWidth: 220
            implicitHeight: Theme.controlHeight
            text: row.v === undefined ? "" : String(row.v)
            leftPadding: Theme.s3
            rightPadding: Theme.s3
            verticalAlignment: TextInput.AlignVCenter
            color: Theme.fg
            font.family: Theme.fontFamily
            font.pixelSize: Theme.bodySize
            placeholderText: qsTr("Empty")
            placeholderTextColor: Theme.fgDim
            Placeholder {}
            Accessible.name: row.spec.title
            onEditingFinished: Store.setValue(row.moduleId, row.spec.key, text)
            background: Rectangle {
                radius: Theme.radiusControl
                color: Theme.card
                border.width: tf.activeFocus ? 2 : Theme.hairline
                border.color: tf.activeFocus ? Theme.focusRing : Theme.edge
            }
        }
    }
    Component {   // an id (an app): picked by name from the ones installed, never typed
        id: pickC
        DropDown {
            readonly property var known: { row.rev; return Store.itemChoices(row.spec.items, []) }
            choices: {
                var c = known.map(function(k) { return [k, Store.itemInfo(row.spec.items, k).title] })
                if (row.v && known.indexOf(row.v) < 0)      // set to something not installed: show it as it is
                    c.unshift([row.v, qsTr("%1 (not installed)").arg(row.v)])
                return c
            }
            current: row.v
            accessibleName: row.spec.title
            onPicked: function(value) { Store.setValue(row.moduleId, row.spec.key, value) }
        }
    }
    Component {
        id: listC
        ListEditor {
            objectName: "list-" + row.spec.key
            shortcuts: !!row.spec.shortcut
            items: row.spec.items || ""
            ordered: !!row.spec.ordered
            addLabel: row.spec.addLabel ? row.spec.addLabel
                    : row.spec.shortcut ? qsTr("Add shortcut") : qsTr("Add to %1").arg(row.spec.title.toLowerCase())
            values: row.v || []
            accessibleName: row.spec.title
            onChanged: function(vals) { Store.setValue(row.moduleId, row.spec.key, vals) }
        }
    }
    Component {
        id: variantC
        Row {
            spacing: Theme.s2
            Label {
                text: String(row.v)
                dim: true
                role: "caption"
                width: Math.min(implicitWidth, 200)
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
            }
            Button { text: qsTr("Edit"); anchors.verticalCenter: parent.verticalCenter; Accessible.description: row.spec.title }
        }
    }

    Rectangle {
        visible: !row.last
        anchors.bottom: parent.bottom
        x: Theme.s4
        width: parent.width - Theme.s4
        height: Theme.hairline
        color: Theme.divider
    }
}
