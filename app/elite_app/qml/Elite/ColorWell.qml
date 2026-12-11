import QtQuick
import QtQuick.Templates as T

// A colour: the swatch and its hex. Opens a small palette with a field for any hex colour.
T.Button {
    id: control
    property color value: "#8fa8c8"
    property string accessibleName: ""
    property var swatches: ["#8fa8c8", "#a8b8d8", "#b8a8d8", "#d8a8c8", "#e8b8a8", "#d8c898",
                           "#a8d8b8", "#98c8d8", "#c8ccd4", "#ffffff", "#5e6b7a", "#1e2025"]
    signal picked(color value)
    // A colour code as typed: #rgb or #rrggbb, the # optional. Returns "#rrggbb", or "" if it isn't one.
    function parse(text) {
        var t = String(text).trim().toLowerCase()
        if (t.charAt(0) === "#") t = t.substring(1)
        if (/^[0-9a-f]{3}$/.test(t)) t = t.charAt(0) + t.charAt(0) + t.charAt(1) + t.charAt(1) + t.charAt(2) + t.charAt(2)
        return /^[0-9a-f]{6}$/.test(t) ? "#" + t : ""
    }
    function choose(c) { control.value = c; control.picked(c); pop.close() }
    implicitHeight: Theme.controlHeight
    implicitWidth: row.implicitWidth + 2 * Theme.s2
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.description: String(value).toUpperCase()
    onClicked: pop.open()

    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: Theme.s2
            Text {
                text: String(control.value).toUpperCase()
                font.family: Theme.fontFamily
                font.pixelSize: Theme.bodySize
                font.features: { "tnum": 1 }
                color: Theme.fgDim
                anchors.verticalCenter: parent.verticalCenter
            }
            Rectangle {
                width: 32; height: 20; radius: Theme.radiusInner
                color: control.value
                border.width: Theme.hairline
                border.color: Theme.edge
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
            code.text = String(control.value)
            y = Theme.dropY(control, implicitHeight, 6, control.Window.height)
        }
        focus: true
        contentItem: Column {
            spacing: 10
            Grid {
                id: palette
                columns: 6
                spacing: 8
                Repeater {
                    model: control.swatches
                    T.Button {
                        id: sw
                        required property var modelData
                        width: 28; height: 28
                        text: modelData
                        Accessible.name: text
                        focusPolicy: Qt.StrongFocus
                        onClicked: control.choose(modelData)
                        background: Rectangle {
                            radius: Theme.radiusControl
                            color: sw.modelData
                            border.width: Qt.colorEqual(sw.modelData, control.value) ? 2 : Theme.hairline
                            border.color: Qt.colorEqual(sw.modelData, control.value) ? Theme.accentControl : Theme.edge
                        }
                        contentItem: Item {}
                        FocusRing { target: sw }
                    }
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
                    accessibleName: qsTr("Colour code")
                    hint: "#3584e4"
                    bad: text.trim() !== "" && control.parse(text) === ""
                    Accessible.description: bad ? qsTr("Use a colour code like #3584e4") : qsTr("Enter applies it")
                    onAccepted: if (control.parse(text) !== "") control.choose(control.parse(text))
                }
                Rectangle {
                    id: typed
                    width: 28; height: 28
                    anchors.verticalCenter: code.verticalCenter
                    radius: Theme.radiusControl
                    color: control.parse(code.text) || "transparent"
                    border.width: Theme.hairline
                    border.color: Theme.edge
                    Accessible.ignored: true
                }
            }
            Label {
                visible: code.bad
                width: palette.width
                role: "caption"
                color: Theme.danger
                text: qsTr("Use a colour code like #3584e4")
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
