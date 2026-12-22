import QtQuick

// A module's live preview, if it has one: it follows the settings as they change. With room (beside
// a page's settings) it is magnified to fill its width, except the previews drawn at real size.
Item {
    id: ms
    property string moduleId: ""
    property url wallpaper: ""
    property bool magnify: false
    readonly property bool has: stages[moduleId] !== undefined
    readonly property real zoom: magnify && loader.item && !loader.item.atRealSize ? Math.max(1, Math.min(1.6, width / 600)) : 1
    readonly property var stages: ({ "fedora-glass": fg, "dash-to-panel": dtp, "trayicons": tray, "wheelguard": wg,
                                     "just-perfection": jp, "spawn": spawnSt, "clipperino": clip, "soundmix": mix, "deja-window": deja, "extension-list": ext })
    visible: has
    implicitHeight: loader.item ? Math.ceil(loader.item.height * zoom) : 0
    height: implicitHeight
    Loader {
        id: loader
        active: ms.has
        sourceComponent: ms.stages[ms.moduleId] || null
        width: ms.width / ms.zoom
        scale: ms.zoom
        transformOrigin: Item.TopLeft
        onLoaded: item.magnified = Qt.binding(function() { return ms.zoom })
    }
    Component { id: fg; StageFedoraGlass { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: dtp; StageDashToPanel { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: tray; StageTrayIcons { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: wg; StageWheelguard { width: parent ? parent.width : 600 } }
    Component { id: jp; StageJustPerfection { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: spawnSt; StageSpawn { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: clip; StageClipperino { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: deja; StageDejaWindow { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: ext; StageExtensionList { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
    Component { id: mix; StageSoundMix { width: parent ? parent.width : 600; wallpaper: ms.wallpaper } }
}
