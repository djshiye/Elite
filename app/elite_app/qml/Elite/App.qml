import QtQuick
import QtQuick.Templates as T

// The Elite window's content, edge to edge: the sidebar (glass when the desktop is blurred
// behind the window), the toolbar and the current page, and the dialog and toast layers.
// The production window (Window.qml) puts this in a frameless card with its shadow; the
// renders put it on a desktop (Desktop.qml). The inputs are what the app reads from GNOME
// and Fedora Glass, plus the prototype's switches for scenarios and review states.
Item {
    id: app
    // ---- from GNOME and Fedora Glass ----------------------------------------------------------
    property bool dark: true
    property bool fedoraGlass: true             // Fedora Glass in use: take its tokens
    property var glassTokens: null              // Fedora Glass's tokens for this scheme, read live by the app
    property string accentName: "blue"
    property real textScale: 1.0
    property bool glass: true                   // the desktop is blurred behind the window
    property bool reduceTransparency: false
    property bool highContrast: false
    property bool reduceMotion: false
    property string buttonLayout: "appmenu:close"
    property bool squareCorners: false          // maximized or tiled
    property url wallpaper: ""                  // org.gnome.desktop.background picture-uri(-dark): file:// jpg or png only
    property url wallpaperBlur: ""
    property string wallpaperOptions: "zoom"    // ... picture-options, primary-color, secondary-color, color-shading-type
    property color wallpaperColor: "#023c88"
    property color wallpaperColor2: "#5789ca"
    property string wallpaperShading: "solid"
    property size screenSize: Qt.size(1920, 1080) // the monitor the window is on, logical px (QScreen)
    // The window's own device pixel ratio, from the window shell. On Wayland with fractional scaling
    // (125%, 150%) Screen.devicePixelRatio reports the output's whole-number scale (2), not the
    // window's 1.25 or 1.5, and hairlines drawn from it fall between device pixels and vanish.
    property real windowDpr: 0
    readonly property string fontFamily: Theme.fontFamily   // for test drivers: which family drew the text
    // ---- prototype and review switches --------------------------------------------------------
    property string scenario: "calm"
    property string page: "overview"            // overview, updates, components, a module id, or all:<module id>
    property string searchText: ""
    property string overlay: ""                 // takeover, reset:<id>, toast:<id>
    property string hoverModule: ""
    property real scroll: 0
    property string focusDemo: ""               // objectName to give keyboard focus to, as Tab would
    property bool sidebarOpen: false            // narrow window: the sidebar slides over the page
    property real motionScale: 1                // frame strips only, see Theme.motionScale
    property bool backgroundPages: true         // make pages in the background (renders turn it off: one page each)
    property string shownPage: ""               // the page on screen now (pages can arrive a few frames after `page`)
    property int pagesMade: 0                   // for test drivers: pages made so far (they are kept)

    implicitWidth: 1180
    implicitHeight: 780
    readonly property bool compact: width < 720
    readonly property real radius: squareCorners ? 0 : Theme.windowRadius
    readonly property string pageKey: searchText !== "" ? "search" : page
    property Item currentPage: pages.current
    signal minimizeRequested()
    signal maximizeRequested()
    signal closeRequested()
    signal moveRequested()

    Binding { target: Theme; property: "dark"; value: app.dark }
    Binding { target: Theme; property: "tokens"; value: app.fedoraGlass ? app.glassTokens : null }
    Binding { target: Theme; property: "accentName"; value: app.accentName }
    Binding { target: Theme; property: "textScale"; value: app.textScale }
    Binding { target: Theme; property: "glass"; value: app.glass }
    Binding { target: Theme; property: "reduceTransparency"; value: app.reduceTransparency }
    Binding { target: Theme; property: "highContrast"; value: app.highContrast }
    Binding { target: Theme; property: "reduceMotion"; value: app.reduceMotion }
    Binding { target: Theme; property: "motionScale"; value: app.motionScale }
    Binding {
        target: Theme; property: "dpr"
        value: app.windowDpr > 0 ? app.windowDpr : (app.Screen.devicePixelRatio > 0 ? app.Screen.devicePixelRatio : 1)
    }
    Binding {
        target: Theme
        property: "popupInsets"
        value: {
            app.x; app.y; app.width; app.height
            var ww = app.Window.width, wh = app.Window.height
            if (!app.Window.window || ww <= 0) return Qt.rect(8, 8, 8, 8)
            var p = app.mapToItem(null, 0, 0)
            return Qt.rect(p.x + 8, p.y + 8, ww - p.x - app.width + 8, wh - p.y - app.height + 8)
        }
    }

    Component.onCompleted: { Store.applyScenario(scenario); applyOverlay(); settle.restart() }
    onScenarioChanged: Store.applyScenario(scenario)
    onOverlayChanged: applyOverlay()

    // Which way the next page arrives: deeper (All settings) from the right, back from the left,
    // anything else rises into place.
    property int navDirection: 0
    function go(target) {
        if (target === "") return
        navDirection = target.indexOf("all:") === 0 && page === target.substring(4) ? 1
                     : page.indexOf("all:") === 0 && target === page.substring(4) ? -1 : 0
        if (target.indexOf("all:") !== 0 && searchText !== "") searchText = ""
        page = target
        if (compact) sidebarOpen = false
    }

    // A page asked for from outside the window: a launch with --page, a click on one of Elite's
    // notifications, gapplication. "takeover" is the overview with the takeover sheet open.
    function openPage(target) {
        if (target === "takeover") {
            go("overview")
            overlay = ""
            overlay = "takeover"
        } else if (target !== "") {
            go(target)
        }
    }

    // Frame strips: start one interaction the way a person would.
    function demo(action) {
        var i = action.indexOf(":"), verb = action.substring(0, i), arg = action.substring(i + 1)
        if (verb === "go") go(arg)
        else if (verb === "overlay") overlay = arg
        else if (verb === "toggle") {
            var sw = find(pages.current, arg)
            if (sw) { sw.toggle(); sw.toggled() }
        }
    }

    // ---- sidebar ------------------------------------------------------------------------------
    Item {
        id: sidebarBox
        objectName: "sidebarBox"
        z: 3
        width: Theme.sidebarWidth
        height: app.height
        x: !app.compact || app.sidebarOpen ? 0 : -width - 24
        visible: !app.compact || x > -width
        Behavior on x { enabled: app.compact; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        Rectangle {   // a floating sidebar casts a shadow over the page
            visible: app.compact
            anchors.fill: parent
            anchors.margins: -1
            anchors.rightMargin: -10
            topLeftRadius: app.radius; bottomLeftRadius: app.radius
            topRightRadius: 12; bottomRightRadius: 12
            color: Theme.alpha(Theme.shade, 0.25)
        }
        Rectangle {
            anchors.fill: parent
            color: app.compact ? Theme.floating : Theme.chrome
            topLeftRadius: app.radius
            bottomLeftRadius: app.radius
            topRightRadius: app.compact ? 12 : 0
            bottomRightRadius: app.compact ? 12 : 0
        }
        Rectangle {
            visible: !app.compact
            anchors.right: parent.right
            width: Theme.hairline
            height: parent.height
            color: Theme.divider
        }
        Sidebar {
            id: sidebar
            anchors.fill: parent
            current: app.searchText !== "" ? "" : (app.page.indexOf("all:") === 0 ? app.page.substring(4) : app.page)
            buttonLayout: app.buttonLayout
            hoverModule: app.hoverModule
            maximized: app.squareCorners
            onNavigate: function(p) { app.go(p) }
            onHovered: function(id) { app.hoverModule = id }
            onCloseRequested: app.closeRequested()
            onMinimizeRequested: app.minimizeRequested()
            onMaximizeRequested: app.maximizeRequested()
            onMoveRequested: app.moveRequested()
        }
    }
    Binding { target: sidebar; property: "searchText"; value: app.searchText }
    Connections {
        target: sidebar
        function onSearchTextChanged() { if (app.searchText !== sidebar.searchText) app.searchText = sidebar.searchText }
    }

    // ---- content ------------------------------------------------------------------------------
    Item {
        id: content
        z: 1
        x: app.compact ? 0 : Theme.sidebarWidth
        width: app.width - x
        height: app.height

        Rectangle {
            anchors.fill: parent
            color: Theme.canvas
            topRightRadius: app.radius
            bottomRightRadius: app.radius
            topLeftRadius: app.compact ? app.radius : 0
            bottomLeftRadius: app.compact ? app.radius : 0
        }

        // The toolbar's leading controls (sidebar, back) come before the page in the Tab order, so
        // they are declared first; the rest of the toolbar is drawn under them.
        Item {
            id: toolbarLead
            z: 2
            width: leadRow.x + leadRow.width
            height: Theme.toolbarHeight
            Row {
                id: leadRow
                x: Theme.s3
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.s2
                WindowButtons {
                    visible: app.compact && layout.split(":")[0].length > 0
                    layout: app.buttonLayout
                    side: "left"
                    maximized: app.squareCorners
                    anchors.verticalCenter: parent.verticalCenter
                    onCloseRequested: app.closeRequested()
                    onMinimizeRequested: app.minimizeRequested()
                    onMaximizeRequested: app.maximizeRequested()
                }
                IconButton {
                    visible: app.compact
                    iconName: "panel-left"
                    text: app.sidebarOpen ? qsTr("Hide sidebar") : qsTr("Show sidebar")
                    tip: text
                    onClicked: app.sidebarOpen = !app.sidebarOpen
                }
                Button {
                    visible: !!app.currentPage && app.currentPage.backTo !== ""
                    kind: "plain"
                    iconName: "chevron-left"
                    text: app.currentPage ? app.currentPage.backLabel : ""
                    Accessible.name: qsTr("Back to %1").arg(text)
                    onClicked: app.go(app.currentPage.backTo)
                }
            }
        }

        Item {
            id: viewport
            y: Theme.toolbarHeight
            width: parent.width
            height: parent.height - y - app.radius
            clip: true
            // Pages are made once and kept, so going back to one is instant (it opens at the top).
            // The first page is made at once. After start-up the others are made in the background,
            // a little between frames, so a click never waits for one; a page that isn't made yet
            // is made the same way while the old page stays on screen. Pages not showing are
            // hidden: no Tab stops, nothing for a screen reader.
            Item {
                id: pages
                width: parent.width
                height: parent.height
                property Item current: null
                property var made: ({})
                property var making: ({})
                property var queue: []
                readonly property string want: app.pageKey
                onWantChanged: show(want)
                Component.onCompleted: show(want)

                function norm(k) {
                    if (k === "overview" || k === "updates" || k === "search" || k === "components" || k.indexOf("all:") === 0) return k
                    return Store.module(k) ? k : "fedora-glass"
                }
                function spec(k) {
                    if (k === "overview") return [overviewC, {}]
                    if (k === "updates") return [updatesC, {}]
                    if (k === "search") return [searchC, {}]
                    if (k === "components") return [componentsC, {}]
                    if (k.indexOf("all:") === 0) return [allC, { moduleId: k.substring(4) }]
                    return [moduleC, { moduleId: k }]
                }
                function adopt(k, page) {
                    page.width = Qt.binding(function() { return pages.width })
                    page.height = Qt.binding(function() { return pages.height })
                    page.navigate.connect(app.go)
                    made[k] = page
                    app.pagesMade = Object.keys(made).length
                }
                function make(k, now, queued) {
                    if (made[k] || making[k]) return
                    var s = spec(k)
                    var props = Object.assign({ visible: false, width: pages.width, height: pages.height }, s[1])
                    if (now || !app.backgroundPages) {
                        adopt(k, s[0].createObject(pages, props))
                        return
                    }
                    var inc = s[0].incubateObject(pages, props, Qt.Asynchronous)
                    making[k] = inc
                    var done = function() {
                        if (inc.status === Component.Loading || inc.status === Component.Null) return
                        delete making[k]
                        if (inc.status === Component.Ready) {
                            adopt(k, inc.object)
                            if (norm(want) === k) show(want)
                        }
                        if (queued) next()
                    }
                    if (inc.status !== Component.Loading) done()
                    else inc.onStatusChanged = function() { done() }
                }
                function next() {
                    while (queue.length) {
                        var k = queue.shift()
                        if (!made[k] && !making[k]) { make(k, false, true); return }
                    }
                }
                function show(key) {
                    var k = norm(key)
                    if (!made[k]) make(k, current === null, false)
                    var page = made[k]
                    if (!page) hurry.restart()
                    if (!page || page === current) return
                    if (current) current.visible = false
                    page.contentY = 0
                    page.visible = true
                    current = page
                    app.shownPage = k
                    enter.restart()
                    settle.restart()
                }
                // A page someone asked for never waits on the background: if it isn't ready after
                // 150 ms, it is finished at once.
                Timer {
                    id: hurry
                    interval: 150
                    onTriggered: {
                        var inc = pages.making[pages.norm(pages.want)]
                        if (inc && inc.status === Component.Loading) inc.forceCompletion()
                    }
                }
                Timer {
                    interval: 300
                    running: app.backgroundPages
                    onTriggered: {
                        var q = ["overview", "updates"]
                        for (var i = 0; i < Store.modules.length; i++) q.push(Store.modules[i].id)
                        pages.queue = q.concat(["search"])
                        pages.next()
                    }
                }
                // Page change: the new page fades in as it moves a few pixels into place. Going
                // deeper it comes from the right, going back from the left, otherwise it rises.
                // With reduced motion it only fades.
                ParallelAnimation {
                    id: enter
                    NumberAnimation { target: pages; property: "opacity"; from: 0; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
                    NumberAnimation { target: pages; property: "y"; from: Theme.reduceMotion || app.navDirection !== 0 ? 0 : 8; to: 0; duration: Theme.slow; easing.type: Easing.OutCubic }
                    NumberAnimation { target: pages; property: "x"; from: Theme.reduceMotion ? 0 : 16 * app.navDirection; to: 0; duration: Theme.slow; easing.type: Easing.OutCubic }
                }
            }
            // Content fades out under the window's bottom edge instead of being cut.
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 20
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.alpha(Theme.canvas, 0) }
                    GradientStop { position: 1; color: Theme.canvas }
                }
            }
        }

        // Toolbar: back or sidebar button, the title once the page's own title has scrolled
        // away, and the window buttons. Dragging it moves the window.
        Item {
            id: toolbar
            width: parent.width
            height: Theme.toolbarHeight
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton
                onPressed: app.moveRequested()
                onDoubleClicked: app.maximizeRequested()
            }
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: Theme.hairline
                color: Theme.divider
                opacity: app.currentPage && app.currentPage.scrolled ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.base } }
            }
            Row {
                anchors.centerIn: parent
                spacing: Theme.s2
                opacity: app.currentPage && app.currentPage.compactTitle ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.fast } }
                ModuleIcon {
                    visible: !!app.currentPage && !!app.currentPage.toolbarModule
                    module: app.currentPage ? app.currentPage.toolbarModule : null
                    size: 18
                    anchors.verticalCenter: parent.verticalCenter
                }
                Label {
                    text: app.currentPage ? app.currentPage.toolbarTitle : ""
                    strong: true
                    wrapMode: Text.NoWrap
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
            WindowButtons {
                anchors.right: parent.right
                anchors.rightMargin: Theme.s4
                anchors.verticalCenter: parent.verticalCenter
                layout: app.buttonLayout
                side: "right"
                maximized: app.squareCorners
                onCloseRequested: app.closeRequested()
                onMinimizeRequested: app.minimizeRequested()
                onMaximizeRequested: app.maximizeRequested()
            }
        }

        Toast {
            id: toast
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height - height - Math.max(Theme.s6, app.radius + Theme.s2) + (shown ? 0 : 12)
            property var saved: ({})
            property string mid: ""
            onAction: { Store.restore(mid, saved); text = "" }
            Connections {   // sentences from the bridge: results of actions, problems from outside
                target: Store
                function onMessage(text) { toast.mid = ""; toast.saved = ({}); toast.actionText = ""; toast.text = text }
            }
            onDismissed: text = ""
        }
    }

    // Narrow window: tapping the page closes the sliding sidebar.
    Rectangle {
        z: 2
        anchors.fill: content
        color: Theme.shade
        opacity: app.compact && app.sidebarOpen ? 0.25 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.base } }
        MouseArea { anchors.fill: parent; onClicked: app.sidebarOpen = false }
    }

    // The window dims under a sheet or an alert (rounded like the window, inside it).
    Rectangle {
        z: 10
        anchors.fill: parent
        radius: app.radius
        color: Theme.scrim
        opacity: takeover.visible || resetAlert.visible ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.base } }
    }

    // The window's edge: a hairline that holds the shape on any wallpaper.
    Rectangle {
        z: 11
        anchors.fill: parent
        radius: app.radius
        color: "transparent"
        border.width: Theme.hairline
        border.color: Theme.windowEdge
    }

    // ---- pages ----------------------------------------------------------------------------------
    Component {
        id: overviewC
        OverviewPage {
            bottomInset: 0
            hoverModule: app.hoverModule
            legendInSidebar: !app.compact
            wallpaper: app.wallpaper
            wallpaperBlur: app.wallpaperBlur
            pictureOptions: app.wallpaperOptions
            primaryColor: app.wallpaperColor
            secondaryColor: app.wallpaperColor2
            shadingType: app.wallpaperShading
            screenSize: app.screenSize
            buttonLayout: app.buttonLayout
            onHovered: function(id) { app.hoverModule = id }
            onOpenTakeover: app.overlay = "takeover"
            onResetSetting: function(mid, key) { Store.reset(mid, key) }
        }
    }
    Component {
        id: moduleC
        ModulePage {
            wallpaper: app.wallpaper
            wallpaperBlur: app.wallpaperBlur
            onAskReset: function(mid) { app.overlay = "reset:" + mid }
        }
    }
    Component { id: allC; AllSettingsPage {} }
    Component { id: updatesC; UpdatesPage {} }
    Component { id: searchC; SearchPage { query: app.searchText } }
    Component { id: componentsC; ComponentsPage {} }

    // ---- dialogs ----------------------------------------------------------------------------------
    TakeoverSheet {
        id: takeover
        host: app
        onClosed: if (app.overlay === "takeover") app.overlay = ""
    }
    Alert {
        id: resetAlert
        host: app
        property string mid: ""
        readonly property var m: Store.module(mid)
        readonly property int n: { Store.revision; return mid ? Store.changedKeys(mid).length : 0 }
        module: m
        title: m ? qsTr("Reset %1?").arg(m.name) : ""
        body: Store.plural(qsTr("%n setting(s) you changed will go back to Elite’s defaults. You can undo this right after.", "", n), n)
        confirmText: qsTr("Reset")
        onConfirmed: app.resetModule(mid)
        onClosed: if (app.overlay.indexOf("reset:") === 0) app.overlay = ""
    }
    function resetModule(mid) {
        toast.saved = Store.resetModule(mid)
        toast.mid = mid
        toast.actionText = qsTr("Undo")
        toast.text = qsTr("%1 is back to Elite’s defaults").arg(Store.module(mid).name)
    }
    function applyOverlay() {
        if (overlay === "takeover") takeover.open()
        else if (overlay.indexOf("reset:") === 0) { resetAlert.mid = overlay.substring(6); resetAlert.open() }
        else if (overlay.indexOf("toast:") === 0) resetModule(overlay.substring(6))
    }

    // ---- review helpers: start scrolled, or with keyboard focus on a named control ---------------
    Timer {
        id: settle
        interval: 60
        onTriggered: {
            if (app.scroll > 0 && app.currentPage) app.currentPage.contentY = app.scroll
            if (app.focusDemo !== "") {
                var it = app.find(app, app.focusDemo)
                if (it) it.forceActiveFocus(Qt.TabFocusReason)
            }
        }
    }
    // Renders: press a named button, as a click would (opens a menu, starts a recording).
    function demoClick(name) {
        var it = find(app, String(name))
        if (it && it.clicked) it.clicked()
    }
    function find(item, name) {
        if (!item) return null
        if (item.objectName === name) return item
        var kids = item.children
        for (var i = 0; i < kids.length; i++) {
            var f = find(kids[i], name)
            if (f) return f
        }
        if (item.contentItem && item.contentItem !== item) return find(item.contentItem, name)
        return null
    }
}
