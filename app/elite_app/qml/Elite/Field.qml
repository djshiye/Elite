import QtQuick
import QtQuick.Templates as T

// A one-line text field. "bad" draws the error edge; the message sits beside it, in words.
T.TextField {
    id: control
    property string accessibleName: ""
    property bool bad: false
    property bool mono: false
    property string hint: ""                 // the empty field's hint, drawn (see Placeholder)
    // What a screen reader says after the name and the text. Qt 6.10 replaces a text field's
    // Accessible.description with its placeholderText when the field is made, and each time
    // accessibility turns on, so with a screen reader running a description set in QML is lost
    // (6.11 and later keep it). Every text field's description therefore rides on placeholderText,
    // which QtQuick.Templates fields never draw: Qt then says it on every version.
    property string description: ""
    placeholderText: description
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
    Placeholder { hint: control.hint }
    background: Rectangle {
        radius: Theme.radiusControl
        color: Theme.well
        border.width: control.activeFocus || control.bad ? 2 : Theme.hairline
        border.color: control.bad ? Theme.danger : control.activeFocus ? Theme.focusRing : Theme.controlEdge
    }
}
