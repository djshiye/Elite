import QtQuick
import QtQuick.Templates as T
import "gvariant.js" as GV

// A number typed in a field, checked as GLib checks it for the setting's type (whole numbers in
// range, or any number for a double). Empty means "not set", or a value the setting reserves
// for that, such as −1 for Automatic. Up and Down step whole numbers.
T.TextField {
    id: control
    property string vtype: "i"
    property string unit: ""
    property var value: null                 // a number, or null when not set
    property var emptyValue: null            // what an empty field stands for (null: the key is left out)
    property string emptyText: qsTr("Not set")
    property string defaultWords: ""         // Elite's default in words ("130 ms", "Automatic"), for screen readers
    property string accessibleName: ""
    property bool showError: false           // renders only
    readonly property bool isEmptyValue: value === null || emptyValue !== null && value === emptyValue
    readonly property var parsed: text.trim() === "" ? { ok: true, value: emptyValue } : GV.parse(vtype, text.trim())
    readonly property bool bad: !parsed.ok || showError
    readonly property string error: showError ? qsTr("Use a whole number, 0 or more.")
                                  : parsed.ok ? "" : parsed.error + "."
    signal edited(var v)
    implicitWidth: Math.max(120, unitLabel.implicitWidth + 96)
    implicitHeight: Theme.controlHeight
    leftPadding: Theme.s3
    rightPadding: Theme.s3 + (unitLabel.visible ? unitLabel.implicitWidth + Theme.s1 : 0)
    horizontalAlignment: TextInput.AlignRight
    verticalAlignment: TextInput.AlignVCenter
    color: Theme.fg
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    font.features: { "tnum": 1 }
    selectByMouse: true
    selectionColor: Theme.accentFill
    selectedTextColor: Theme.onAccent
    placeholderTextColor: Theme.fgDim
    inputMethodHints: vtype === "d" ? Qt.ImhFormattedNumbersOnly : Qt.ImhDigitsOnly
    Accessible.role: Accessible.EditableText
    Accessible.name: accessibleName
    // The value in words, as the default is written: "130 ms", or the empty text ("Automatic").
    readonly property string valueWords: text.trim() === "" ? emptyText
        : parsed.ok && parsed.value !== null ? Store.withUnit(Store.numText(parsed.value), unit) : text
    // What a screen reader adds to the name (which says the unit): an error; otherwise the empty
    // text when the field is empty, and Elite's default when the value is not at it
    // (Store.controlDescription, as sliders and steppers). It rides on placeholderText, never
    // Accessible.description, which Qt 6.10 drops (see Field.description).
    placeholderText: bad ? error : Store.controlDescription(valueWords, text.trim(), defaultWords)
    // The value as text. It is put in the field when the value changes from outside (Use default,
    // a reorder), never in answer to the field's own typing: writing the text back while a key is
    // being handled made every second Backspace do nothing.
    readonly property string shown: isEmptyValue ? "" : (showError ? "13.5" : String(value))
    property bool typing: false
    onShownChanged: if (!typing) text = shown
    Component.onCompleted: text = shown
    onTextEdited: {
        typing = true
        if (parsed.ok) edited(parsed.value)
        typing = false
    }
    Keys.onPressed: function(e) {
        if (vtype === "d" || !(e.key === Qt.Key_Up || e.key === Qt.Key_Down)) return
        var cur = parsed.ok && parsed.value !== null ? parsed.value : 0
        var next = cur + (e.key === Qt.Key_Up ? 1 : -1)
        var r = GV.parse(vtype, String(next))
        if (r.ok) {
            typing = true
            text = String(next)
            edited(next)
            typing = false
        }
        e.accepted = true
    }
    Placeholder { hint: control.emptyText }
    Text {
        id: unitLabel
        visible: control.unit !== "" && control.text !== ""
        text: control.unit
        textFormat: Text.PlainText
        anchors.right: parent.right
        anchors.rightMargin: Theme.s3
        anchors.verticalCenter: parent.verticalCenter
        font.family: Theme.fontFamily
        font.pixelSize: Theme.bodySize
        color: Theme.fgDim
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.well
        border.width: control.activeFocus || control.bad ? 2 : Theme.hairline
        border.color: control.bad ? Theme.danger : control.activeFocus ? Theme.focusRing : Theme.controlEdge
    }
}
