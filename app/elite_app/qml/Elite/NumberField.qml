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
    placeholderText: emptyText
    placeholderTextColor: Theme.fgDim
    inputMethodHints: vtype === "d" ? Qt.ImhFormattedNumbersOnly : Qt.ImhDigitsOnly
    Accessible.role: Accessible.EditableText
    Accessible.name: accessibleName
    Accessible.description: bad ? error : (unit ? unit : "")
    text: isEmptyValue ? "" : (showError ? "13.5" : String(value))
    onTextEdited: if (parsed.ok) edited(parsed.value)
    Keys.onPressed: function(e) {
        if (vtype === "d" || !(e.key === Qt.Key_Up || e.key === Qt.Key_Down)) return
        var cur = parsed.ok && parsed.value !== null ? parsed.value : 0
        var next = cur + (e.key === Qt.Key_Up ? 1 : -1)
        var r = GV.parse(vtype, String(next))
        if (r.ok) { text = String(next); edited(next) }
        e.accepted = true
    }
    Placeholder {}
    Text {
        id: unitLabel
        visible: control.unit !== "" && control.text !== ""
        text: control.unit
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
