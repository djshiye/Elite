import QtQuick

// The hint in an empty text field. QtQuick.Templates leaves drawing it to the style, so
// Elite's fields draw it themselves, in the secondary text colour (4.5:1). The hint never goes in
// placeholderText: Qt makes placeholderText a text field's accessible description, and Elite's
// fields use it for just that (see Field.description).
Text {
    property Item field: parent
    property string hint: ""
    x: field.leftPadding
    y: field.topPadding
    width: field.width - field.leftPadding - field.rightPadding
    height: field.height - field.topPadding - field.bottomPadding
    text: hint
    textFormat: Text.PlainText
    font.family: field.font.family
    font.pixelSize: field.font.pixelSize
    color: field.placeholderTextColor
    verticalAlignment: field.verticalAlignment
    horizontalAlignment: field.horizontalAlignment
    elide: Text.ElideRight
    visible: field.length === 0 && field.preeditText === ""
    Accessible.ignored: true
}
