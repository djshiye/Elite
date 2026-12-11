import QtQuick

// The hint in an empty text field. QtQuick.Templates leaves drawing it to the style, so
// Elite's fields draw it themselves, in the secondary text colour (4.5:1). Fields pass the hint
// here (hint) rather than as placeholderText: Qt makes a placeholderText the field's accessible
// description, so a screen reader would read "Not set" or "Empty" for a field that holds a value.
Text {
    property Item field: parent
    property string hint: field.placeholderText
    x: field.leftPadding
    y: field.topPadding
    width: field.width - field.leftPadding - field.rightPadding
    height: field.height - field.topPadding - field.bottomPadding
    text: hint
    font.family: field.font.family
    font.pixelSize: field.font.pixelSize
    color: field.placeholderTextColor
    verticalAlignment: field.verticalAlignment
    horizontalAlignment: field.horizontalAlignment
    elide: Text.ElideRight
    visible: field.length === 0 && field.preeditText === ""
    Accessible.ignored: true
}
