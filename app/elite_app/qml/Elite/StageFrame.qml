import QtQuick
import QtQuick.Effects
import QtQuick.Window

// A preview stage: a slice of the desktop behind a module's part of it, drawn cheaply from
// the settings on the page, so a change shows here at once. The real desktop shows the
// real thing; the caption under the stage says so.
Item {
    id: frame
    property url wallpaper: ""
    property bool showWallpaper: true
    property real wants: 0                // the width that shows all of it, for one that can't be drawn smaller
    property bool atRealSize: false       // drawn at the size it has on the desktop: never magnified
    property real magnified: 1            // how much ModuleStage magnifies it (its words below stay as they are)
    // The caption says what the stage shows, in every state the module can be in: one sentence
    // each, so a module that crashed is never called "off".
    property string moduleId: ""
    property string onText: ""            // while the module runs
    property string offText: ""           // while it is off (or a setting turns this part off)
    property bool settingOff: false
    readonly property string modState: { Store.revision; return moduleId !== "" ? Store.status(moduleId).state : "on" }
    readonly property bool running: modState !== "off" && modState !== "not-installed"
    property string caption: {
        var m = moduleId !== "" ? Store.module(moduleId) : null, name = m ? m.name : ""
        switch (modState) {
        case "off": case "not-installed": return offText
        case "error": return qsTr("%1 stopped working, so your desktop doesn’t show this right now. The preview shows your settings.").arg(name)
        case "needs-relogin": return qsTr("%1 starts after you log out and back in. The preview shows your settings.").arg(name)
        case "checking": return qsTr("Checking how %1 is doing. The preview shows your settings.").arg(name)
        case "outdated": return qsTr("This version of %1 doesn’t run on GNOME %2 yet. The preview shows your settings.").arg(name).arg(Store.gnomeVersion)
        }
        return settingOff ? offText : onText
    }
    default property alias scene: sceneItem.data
    property alias sceneItem: sceneItem
    property alias wallpaperItem: wp
    implicitHeight: 200
    height: implicitHeight + (caption !== "" ? (captionLabel.implicitHeight + Theme.s2) / magnified : 0)
    Accessible.role: Accessible.Graphic
    Accessible.name: qsTr("Preview")
    Accessible.description: caption

    Rectangle {
        id: maskShape
        width: frame.width
        height: frame.implicitHeight
        radius: Theme.radiusCard / frame.magnified
        visible: false
        layer.enabled: true
        layer.textureSize: Qt.size(width * Theme.dpr * frame.magnified, height * Theme.dpr * frame.magnified)
    }
    Item {
        id: clipLayer
        width: frame.width
        height: frame.implicitHeight
        layer.enabled: true
        layer.textureSize: Qt.size(width * Theme.dpr * frame.magnified, height * Theme.dpr * frame.magnified)
        layer.effect: MultiEffect {
            maskEnabled: true
            maskSource: maskShape
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0; color: Theme.dark ? "#2a3140" : "#c9d3e2" }
                GradientStop { position: 1; color: Theme.dark ? "#141820" : "#e9edf3" }
            }
        }
        Image {
            id: wp
            anchors.fill: parent
            source: frame.showWallpaper ? frame.wallpaper : ""
            fillMode: Image.PreserveAspectCrop
            verticalAlignment: Image.AlignBottom
            smooth: true
            visible: source != ""
        }
        Item {
            id: sceneItem
            anchors.fill: parent
        }
    }
    Rectangle {
        width: frame.width
        height: frame.implicitHeight
        radius: Theme.radiusCard / frame.magnified
        color: "transparent"
        border.width: Theme.hairline / frame.magnified
        border.color: Theme.edge
    }
    Label {
        id: captionLabel
        y: frame.implicitHeight + Theme.s2 / frame.magnified
        width: frame.width * frame.magnified
        scale: 1 / frame.magnified
        transformOrigin: Item.TopLeft
        leftPadding: Theme.s1
        text: frame.caption
        role: "caption"
        dim: true
        visible: text !== ""
    }
}
