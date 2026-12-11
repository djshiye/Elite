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
        onAboutToShow: y = Theme.dropY(control, implicitHeight, 6, control.Window.height)
        focus: true
        contentItem: Grid {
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
                    onClicked: { control.value = modelData; control.picked(modelData); pop.close() }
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
        background: Rectangle {
            radius: Theme.radiusCard
            color: Theme.floating
            border.width: Theme.hairline
            border.color: Theme.glassEdge
        }
    }
}
