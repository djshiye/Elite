import QtQuick
import QtQuick.Templates as T

// The window's buttons, from GNOME's button-layout (org.gnome.desktop.wm.preferences):
// "appmenu:close" (GNOME's default), ":minimize,maximize,close", "close,minimize,maximize:" ...
// side: "left" or "right" says which half of the layout string this instance draws.
Row {
    id: root
    property string layout: "appmenu:close"
    property string side: "right"
    property bool maximized: false
    signal minimizeRequested()
    signal maximizeRequested()
    signal closeRequested()
    spacing: Theme.s3
    readonly property var names: {
        var halves = layout.split(":")
        var part = side === "left" ? halves[0] : (halves.length > 1 ? halves[1] : "")
        return part.split(",").filter(function(n) { return n === "minimize" || n === "maximize" || n === "close" })
    }
    Repeater {
        model: root.names
        T.Button {
            id: b
            required property string modelData
            width: 24
            height: 24
            focusPolicy: Qt.TabFocus
            hoverEnabled: true
            text: modelData === "close" ? qsTr("Close") : (modelData === "minimize" ? qsTr("Minimize")
                  : (root.maximized ? qsTr("Restore") : qsTr("Maximize")))
            Accessible.role: Accessible.Button
            Accessible.name: text
            onClicked: modelData === "close" ? root.closeRequested()
                       : (modelData === "minimize" ? root.minimizeRequested() : root.maximizeRequested())
            background: Rectangle {
                radius: 12
                color: b.down ? Theme.pressed : (b.hovered ? Theme.alpha(Theme.fg, Theme.dark ? 0.18 : 0.12) : Theme.alpha(Theme.fg, Theme.dark ? 0.10 : 0.07))
            }
            contentItem: Item {
                Icon {
                    anchors.centerIn: parent
                    size: 14
                    weight: 2.4
                    color: Theme.fg
                    name: b.modelData === "close" ? "x" : (b.modelData === "minimize" ? "minus" : (root.maximized ? "minimize-2" : "maximize-2"))
                }
            }
            FocusRing { target: b; controlRadius: 12 }
        }
    }
}
