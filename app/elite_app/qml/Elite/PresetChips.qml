import QtQuick

// A number picked from a few values people usually want ("Never", "1 week", "1 month"), with
// "Custom" for any other: then a stepper shows beside the choices for the exact number. A value
// set elsewhere that isn't one of them shows as Custom, with its number in the stepper.
// The choices are one Tab stop (as Segmented), the stepper a second one while it shows.
Item {
    id: root
    property var spec: ({})
    property var value
    property string accessibleName: ""
    property string listPlace: ""
    signal picked(var x)
    property bool customOpen: false
    readonly property var presets: spec.presets || []
    readonly property bool isPreset: {
        for (var i = 0; i < presets.length; i++) if (Math.abs(Number(value) - presets[i]) < 1e-9) return true
        return false
    }
    readonly property bool showCustom: customOpen || !isPreset
    // A word when the setting has one for it ("Never", "1 week"), else the bare number: the unit is
    // in the setting's name and in the stepper.
    function chipText(p) {
        var w = spec.special ? spec.special[String(p)] : undefined
        return w !== undefined ? w : Store.numText(p)
    }
    implicitWidth: flow.implicitWidth
    implicitHeight: Theme.controlHeight
    // No accessible object of its own: the choices are the group a screen reader hears, with this name.

    Row {
        id: flow
        spacing: Theme.s2
        Segmented {
            id: seg
            objectName: "presets-" + (root.spec.key || "")
            model: root.presets.map(function(p) { return [p, root.chipText(p)] }).concat([["custom", qsTr("Custom")]])
            current: root.showCustom ? "custom" : Number(root.value)
            accessibleName: root.accessibleName
            listPlace: root.listPlace
            onActivated: function(v) {
                if (v === "custom") {
                    root.customOpen = true
                    Qt.callLater(function() { if (stepper.visible) stepper.forceActiveFocus(Qt.TabFocusReason) })
                } else {
                    root.customOpen = false
                    root.picked(v)
                }
                seg.current = Qt.binding(function() { return root.showCustom ? "custom" : Number(root.value) })
            }
        }
        Stepper {
            id: stepper
            visible: root.showCustom
            readonly property real stored: Math.round(Number(root.value))
            from: Math.max(isFinite(stored) ? Math.min(root.spec.min, stored) : root.spec.min, -999999)
            to: Math.min(isFinite(stored) ? Math.max(root.spec.max, stored) : root.spec.max, 999999)
            value: Math.round(Number(root.value))
            stepSize: Math.max(1, Math.round(root.spec.step || 1))
            defaultValue: root.spec["default"]
            unit: root.spec.unit || ""
            special: root.spec.special || null
            accessibleName: qsTr("Custom %1").arg(Store.named(String(root.spec.title || ""), root.spec.unit, false).toLowerCase())
            onValueModified: {
                root.picked(value)
                value = Qt.binding(function() { return Math.round(Number(root.value)) })
            }
        }
    }
}
