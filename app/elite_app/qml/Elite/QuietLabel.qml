import QtQuick

// Text in Elite's type ramp, with no accessible object of its own: for words that are already
// part of another item's name (a setting's title and caption are its row's and control's name).
// Label is this plus its words for a screen reader. Type ramp: caption 12, body 14, headline 17, title 22, large 28 (x text scale),
// in three weights. Tracking follows Inter's dynamic metrics. Numbers can be tabular.
Text {
    id: label
    property string role: "body"          // caption, body, headline, title, large
    property bool strong: false            // semibold
    property bool dim: false               // secondary text colour
    property bool tabular: false
    readonly property real _px: role === "caption" ? Theme.captionSize
                              : role === "headline" ? Theme.headlineSize
                              : role === "title" ? Theme.titleSize
                              : role === "large" ? Theme.largeSize : Theme.bodySize
    font.family: Theme.fontFamily
    font.pixelSize: _px
    font.weight: role === "title" || role === "large" ? Theme.bold
               : (strong || role === "headline" ? Theme.semibold : Theme.regular)
    font.letterSpacing: Theme.tracking(_px)
    font.features: tabular ? { "tnum": 1 } : {}
    lineHeightMode: Text.FixedHeight
    lineHeight: Math.round(Theme.lineHeight(_px))
    color: dim ? Theme.fgDim : Theme.fg
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    // Keep the last line from ending on one short word.
    elide: Text.ElideNone
}
