import QtQuick

// A module's live preview, if it has one: it follows the settings as they change. With room (beside
// a page's settings) it is drawn to fill its width, larger or a little smaller, except the previews at
// real size. Everbar does several jobs, so it has a preview for each and a choice between them.
Item {
    id: ms
    property string moduleId: ""
    property url wallpaper: ""
    property bool magnify: false
    readonly property bool has: stages[moduleId] !== undefined
    readonly property real zoom: magnify && loader.item && !loader.item.atRealSize ? Math.max(0.8, Math.min(1.6, width / 560)) : 1
    readonly property real wants: choice ? 760 : loader.item ? loader.item.wants : 0    // the same for all of Everbar's
    readonly property var stages: ({ "fedora-glass": fg, "everbar": bars[view], "trayicons": tray, "wheelguard": wg,
                                     "spawn": spawnSt, "clipperino": clip, "soundmix": mix })
    property string view: "bar"
    readonly property var bars: ({ "bar": bar, "desktop-tweaks": tweaks, "window-memory": windows, "extension-menu": menu })
    readonly property bool choice: moduleId === "everbar"
    readonly property real choiceH: choice ? views.height + Theme.s3 : 0
    // Beside the settings, the preview follows the part whose setting is pointed at. Above them it would push the
    // settings away from the pointer, so there it changes only when it is asked to.
    readonly property string pointed: Store.pointedSetting
    onPointedChanged: {
        if (!choice || !magnify || pointed.indexOf("everbar:") !== 0) return
        var key = pointed.substring(8), at = key.indexOf(".")
        var part = at < 0 ? "bar" : key.indexOf("parts.") === 0 ? key.substring(6) : key.substring(0, at)
        if (bars[part]) view = part
    }
    visible: has
    implicitHeight: loader.item ? Math.ceil(loader.item.height * zoom + choiceH) : 0
    height: implicitHeight
    Segmented {
        id: views
        visible: ms.choice
        accessibleName: qsTr("What the preview shows")
        model: [["bar", qsTr("Taskbar")], ["desktop-tweaks", qsTr("Desktop")], ["window-memory", qsTr("Windows")],
                ["extension-menu", qsTr("Extensions")]]
        current: ms.view
        onActivated: function(v) { ms.view = v }
    }
    Loader {
        id: loader
        y: ms.choiceH
        active: ms.has
        sourceComponent: ms.stages[ms.moduleId] || null
        width: ms.width / ms.zoom
        scale: ms.zoom
        transformOrigin: Item.TopLeft
        onLoaded: item.magnified = Qt.binding(function() { return ms.zoom })
    }
    Component { id: fg; StageFedoraGlass { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: bar; StageEverbar { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: tray; StageTrayIcons { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: wg; StageWheelguard { width: parent ? parent.width : 600 } }
    Component { id: tweaks; StageEverbarDesktop { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: spawnSt; StageSpawn { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: clip; StageClipperino { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: windows; StageEverbarWindows { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: menu; StageEverbarExtensions { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: mix; StageSoundMix { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
}
