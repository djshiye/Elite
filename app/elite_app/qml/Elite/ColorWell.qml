import QtQuick
import QtQuick.Templates as T
import "css.js" as Css

// A colour: the swatch and its code. Opens a small palette with a field for any colour code.
// A colour with an opacity of its own (stored as CSS, like rgba(238,238,236,0.1)) also gets an
// Opacity slider, keeps its opacity when a swatch is picked, and is written back as CSS.
T.Button {
    id: control
    // As stored: "#rrggbb" or "#rgb", or CSS: rgb(), rgba(), #rrggbbaa or transparent.
    property string value: "#8fa8c8"
    // The setting is stored as CSS and may let the background through.
    property bool alpha: false
    property string accessibleName: ""
    property string listPlace: ""         // in a long list, where it is ("3 of 207"): said after the rest
    property var swatches: ["#8fa8c8", "#a8b8d8", "#b8a8d8", "#d8a8c8", "#e8b8a8", "#d8c898",
                           "#a8d8b8", "#98c8d8", "#c8ccd4", "#ffffff", "#5e6b7a", "#1e2025"]
    // What a screen reader calls each swatch: a choice is named in words, its code after.
    property var swatchNames: [qsTr("Soft blue"), qsTr("Periwinkle"), qsTr("Lavender"), qsTr("Orchid"),
                               qsTr("Peach"), qsTr("Sand"), qsTr("Mint"), qsTr("Sky blue"), qsTr("Silver"),
                               qsTr("White"), qsTr("Slate"), qsTr("Charcoal")]
    // The new value, written the way the setting stores it.
    signal picked(string value)
    // {r, g, b, a}, or null when the stored text isn't a colour.
    readonly property var c: Css.parse(value)
    readonly property string codeText: c ? Css.hex(c).toUpperCase() + (c.a < 1 ? " · " + Math.round(c.a * 100) + "%" : "")
                                         : String(value)
    // A colour code as typed (the # optional), as this setting stores it, or "" if it can't be stored:
    // a colour that lets the background through needs a setting that has an opacity. A plain code
    // (#3584e4) changes the colour and keeps the opacity, as a swatch does; rgba() sets both.
    function parse(text) {
        var t = String(text).trim().toLowerCase()
        var plain = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/.test(t)
        var n = plain ? Css.parse("#" + t.replace("#", "")) : Css.parse(t)
        if (!n) return ""
        if (!control.alpha) return n.a < 1 ? "" : Css.hex(n)
        if (plain && control.c && control.c.a > 0) n.a = control.c.a
        return Css.text(n)
    }
    function commit(text) { control.value = text; control.picked(text) }
    // A swatch keeps the colour's own opacity: it picks the colour, not how much shows through.
    function pickSwatch(hex) {
        var n = Css.parse(hex)
        if (control.alpha && control.c && control.c.a > 0) n.a = control.c.a
        commit(control.alpha ? Css.text(n) : Css.hex(n))
        pop.close()
    }
    function setOpacity(percent) {
        var n = control.c || { r: 0, g: 0, b: 0, a: 1 }
        commit(Css.text({ r: n.r, g: n.g, b: n.b, a: Math.round(percent) / 100 }))
    }
    implicitHeight: Theme.controlHeight
    implicitWidth: row.implicitWidth + 2 * Theme.s2
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.description: (c ? Css.words(value) : String(value)) + (listPlace !== "" ? ". " + listPlace : "")
    onClicked: pop.open()

    // A colour over a checkerboard when it lets the background through, so the transparency shows.
    component Swatch: Item {
        id: swatch
        property var colour: null
        property real radius: Theme.radiusInner
        Loader {
            anchors.fill: parent
            active: swatch.colour !== null && swatch.colour.a < 1
            sourceComponent: Grid {
                columns: 4
                Repeater {
                    model: 8
                    Rectangle {
                        required property int index
                        width: swatch.width / 4
                        height: swatch.height / 2
                        color: (index + Math.floor(index / 4)) % 2 ? "#c8ccd2" : "#ffffff"
                        topLeftRadius: index === 0 ? swatch.radius : 0
                        topRightRadius: index === 3 ? swatch.radius : 0
                        bottomLeftRadius: index === 4 ? swatch.radius : 0
                        bottomRightRadius: index === 7 ? swatch.radius : 0
                    }
                }
            }
        }
        Rectangle {
            anchors.fill: parent
            radius: swatch.radius
            color: swatch.colour ? Css.qt(swatch.colour) : "transparent"
            border.width: Theme.hairline
            border.color: Theme.controlEdge        // 3:1 on the card and the popup, so a colour like them still shows
        }
    }

    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: Theme.s2
            Text {
                text: control.codeText
                textFormat: Text.PlainText
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                font.features: { "tnum": 1 }
                color: Theme.fgDim
                anchors.verticalCenter: parent.verticalCenter
            }
            Swatch {
                width: 32; height: 20
                colour: control.c
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    background: Rectangle {
        radius: Theme.radiusControl
        color: control.down ? Theme.pressed : (control.hovered ? Theme.hover : "transparent")
    }
    FocusRing { target: control; controlRadius: Theme.radiusControl }

    T.Popup {
        implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset, implicitContentWidth + leftPadding + rightPadding)
        implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset, implicitContentHeight + topPadding + bottomPadding)
        id: pop
        x: control.width - width
        padding: 12
        leftMargin: Theme.popupInsets.x
        topMargin: Theme.popupInsets.y
        rightMargin: Theme.popupInsets.width
        bottomMargin: Theme.popupInsets.height
        onAboutToShow: {
            // the code as the row shows it, in capitals; the opacity has its own slider
            code.text = control.c ? Css.hex(control.c).toUpperCase() : String(control.value)
            y = Theme.dropY(control, implicitHeight, 6, control.Window.height)
        }
        // Focus starts on the swatch of the current colour, or on the code field when none is: a
        // keyboard or a screen reader is in the palette as soon as it opens, the first time too.
        onOpened: {
            for (var i = 0; i < swatchRep.count; i++) {
                var sw = swatchRep.itemAt(i)
                if (sw && sw.current) { sw.forceActiveFocus(Qt.PopupFocusReason); return }
            }
            code.forceActiveFocus(Qt.PopupFocusReason)
        }
        focus: true
        contentItem: Column {
            spacing: 10
            Grid {
                id: palette
                columns: 6
                spacing: 8
                Repeater {
                    id: swatchRep
                    model: control.swatches
                    T.Button {
                        id: sw
                        required property var modelData
                        required property int index
                        readonly property bool current: control.c !== null && Css.hex(control.c) === modelData
                        width: 28; height: 28
                        text: modelData
                        // "Soft blue, #8FA8C8, current"
                        Accessible.name: (index < control.swatchNames.length ? control.swatchNames[index] + ", " : "")
                                         + String(modelData).toUpperCase() + (current ? ", " + qsTr("current") : "")
                        focusPolicy: Qt.StrongFocus
                        onClicked: control.pickSwatch(modelData)
                        background: Rectangle {
                            radius: Theme.radiusControl
                            color: sw.modelData
                            border.width: sw.current ? 2 : Theme.hairline
                            // 3:1 on the popup: the swatch of the popup's own color still shows as one
                            border.color: sw.current ? Theme.accentControl : Theme.controlEdge
                        }
                        contentItem: Item {}
                        FocusRing { target: sw }
                    }
                }
            }
            // How much of the background shows through: only for a setting that has an opacity.
            Row {
                visible: control.alpha
                spacing: 8
                Label {
                    id: opacityLabel
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Opacity")
                }
                Slider {
                    objectName: "colourOpacity"
                    width: palette.width - 8 - opacityLabel.width
                    from: 0; to: 100; stepSize: 1
                    value: control.c ? Math.round(control.c.a * 100) : 100
                    accessibleName: qsTr("Opacity, %1, percent").arg(control.accessibleName)
                    format: function(x) { return Math.round(x) + "%" }
                    onMoved: function(x) { control.setOpacity(x) }
                }
            }
            // Any colour: its code, applied with Enter. The swatch beside it shows what Enter gives.
            Row {
                spacing: 8
                Field {
                    id: code
                    objectName: "colourCode"
                    width: palette.width - 8 - typed.width
                    mono: true
                    accessibleName: qsTr("Color code")
                    hint: "#3584e4"
                    bad: text.trim() !== "" && control.parse(text) === ""
                    description: bad ? badLine.text : qsTr("Enter applies it")
                    onAccepted: if (control.parse(text) !== "") { control.commit(control.parse(text)); pop.close() }
                }
                Swatch {
                    id: typed
                    width: 28; height: 28
                    anchors.verticalCenter: code.verticalCenter
                    radius: Theme.radiusControl
                    colour: control.parse(code.text) !== "" ? Css.parse(control.parse(code.text)) : null
                    Accessible.ignored: true
                }
            }
            Label {
                id: badLine
                visible: code.bad
                width: palette.width
                role: "caption"
                color: Theme.danger
                wrapMode: Text.Wrap
                text: control.alpha ? qsTr("Use a color code like #3584e4 or rgba(53,132,228,0.5)")
                                    : qsTr("Use a color code like #3584e4")
                Accessible.ignored: true      // the field's own description says it
            }
        }
        background: Rectangle {
            radius: Theme.radiusCard
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
        }
    }
}
