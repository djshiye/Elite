import QtQuick
import QtQuick.Templates as T

// A one-line text field. "bad" draws the error edge; the message sits beside it, in words.
T.TextField {
    id: control
    property string accessibleName: ""
    property bool bad: false
    property bool mono: false
    property string hint: ""                 // the empty field's hint (see Placeholder: not placeholderText)
    implicitWidth: 220
    implicitHeight: Theme.controlHeight
    leftPadding: Theme.s3
    rightPadding: Theme.s3
    verticalAlignment: TextInput.AlignVCenter
    color: enabled ? Theme.fg : Theme.fgDisabled
    font.family: mono ? Theme.monoFamily : Theme.fontFamily
    font.pixelSize: mono ? Theme.bodySize - 1 : Theme.bodySize
    selectByMouse: true
    selectionColor: Theme.accentFill
    selectedTextColor: Theme.onAccent
    placeholderTextColor: Theme.fgDim
    Accessible.role: Accessible.EditableText
    Accessible.name: accessibleName
    Placeholder { hint: control.hint !== "" ? control.hint : control.placeholderText }
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.well
        border.width: control.activeFocus || control.bad ? 2 : Theme.hairline
        border.color: control.bad ? Theme.danger : control.activeFocus ? Theme.focusRing : Theme.controlEdge
    }
}
