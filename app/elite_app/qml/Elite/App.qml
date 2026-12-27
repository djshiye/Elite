import QtQuick
import QtQuick.Templates as T

// The Elite window's content, edge to edge: the sidebar (glass when the desktop is blurred
// behind the window), the toolbar and the current page, and the dialog and toast layers.
// The production window (Window.qml) puts this in a frameless card with its shadow; the
// renders put it on a desktop (Desktop.qml). The inputs are what the app reads from GNOME
// and Everglass. It has no review or test hooks: the prototype's tools attach those from
// outside (../Probe.qml), so this file ships as it is.
Item {
    id: app
    // ---- from GNOME and Everglass ----------------------------------------------------------
    property bool dark: true
    property bool fedoraGlass: true             // Everglass in use: take its tokens
    // Everglass's tokens for the current scheme, set from outside: the bridge reads
    // ~/.config/liquid-glass/tokens.json as data; the render and run tools use data/tokens.js.
    property var glassTokens: null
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
    // ---- where the window is ----------------------------------------------------------------------
    property string page: "overview"            // overview, updates, a module id, or all:<module id>
    onPageChanged: if (page === "updates") Store.checkIfStale()
    property string searchText: ""
    property string overlay: ""                 // takeover, shortcuts, about, reset:<id>
    property string hoverModule: ""
    property bool sidebarOpen: false            // narrow window: the sidebar slides over the page
    property bool backgroundPages: true         // make pages in the background (renders turn it off: one page each)
    property string shownPage: ""               // the page on screen now (pages can arrive a few frames after `page`)
    property int pagesMade: 0                   // for test drivers: pages made so far (they are kept)

    implicitWidth: 1180
    implicitHeight: 700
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

    Component.onCompleted: applyOverlay()
    onOverlayChanged: applyOverlay()

    // Which way the next page arrives: deeper (All settings) from the right, back from the left,
    // anything else rises into place.
    property int navDirection: 0
    // Focus after a page change: when it was on the page that goes away (the map, a row of Your
    // changes, See updates, All settings), it moves to the new page's title; when it was in the
    // sidebar, the search field or the toolbar and that is still there, it stays. null: no move asked.
    property var focusNext: null
    function inside(item, scope) {
        for (var p = item; p; p = p.parent) if (p === scope) return true
        return false
    }
    function keyboardFocus(f) {
        // Controls know how they got focus; the map and lists only ever get it from the keyboard.
        return !!f && (f.visualFocus === true || (f.visualFocus === undefined && f.activeFocus === true))
    }
    function placeFocus(byKeys) {
        var p = pages.current
        if (p && p.focusTitle) p.focusTitle(byKeys)
    }
    // A page asked for another page (the map, Your changes, See updates, All settings, Back):
    // focus follows to the new page, wherever it was.
    function goFromPage(target) {
        if (target === page && searchText === "") return
        var f = app.Window.activeFocusItem
        focusNext = !!f && f.visible && keyboardFocus(f)
        go(target)
    }
    // A page asked for from outside the window: a launch with --page, a click on one of Elite's
    // notifications, gapplication. The one way in from outside; it calls go().
    // - "takeover" is the overview with the takeover sheet open (asked again while it is open,
    //   nothing changes).
    // - A sheet or alert that is open keeps its place and the person's work in it: the page asked
    //   for opens when it closes (the last one asked for wins).
    // - A target Elite doesn't know (a module that isn't installed, "search") opens the overview.
    // - When the page changes, focus goes to its title without a ring, so a screen reader says
    //   where the window opened; when it doesn't, focus stays where the person left it.
    property string pendingPage: ""
    readonly property bool modalOpen: Store.sheets > 0 || resetAlert.visible
    onModalOpenChanged: if (!modalOpen && pendingPage !== "") Qt.callLater(app.openPendingPage)
    function openPendingPage() {
        if (modalOpen || pendingPage === "") return
        var t = pendingPage
        pendingPage = ""
        openPage(t)
    }
    function knownPage(t) {
        if (t === "overview" || t === "updates") return true
        if (t.indexOf("all:") === 0) t = t.substring(4)
        return !!Store.module(t)
    }
    function openPage(target) {
        target = String(target || "")
        if (target === "" || (target === "takeover" && overlay === "takeover")) return
        if (modalOpen) { pendingPage = target; return }
        var k = target === "takeover" ? "overview" : knownPage(target) ? target : "overview"
        if (k !== pageKey) focusNext = false
        go(k)
        if (searchText !== "") searchText = ""      // go() keeps a search for All settings; not here
        if (target === "takeover") {
            overlay = ""
            overlay = "takeover"
        }
    }
    function go(target) {
        if (target === "") return
        if (target === page && searchText === "") {     // already here: nothing moves, focus stays
            if (compact) sidebarOpen = false
            return
        }
        var f = app.Window.activeFocusItem
        if (focusNext === null && f && pages.current && inside(f, pages.current)) focusNext = keyboardFocus(f)
        navDirection = target.indexOf("all:") === 0 && page === target.substring(4) ? 1
                     : page.indexOf("all:") === 0 && target === page.substring(4) ? -1 : 0
        if (target.indexOf("all:") !== 0 && searchText !== "") searchText = ""
        page = target
        if (compact) sidebarOpen = false
    }

    // The keys that scroll (Page.scrollKey) work wherever the focus is: with it in the sidebar, whose list has its own
    // use for the arrows, Home and End, Page Up and Page Down do; before anything has it, all of them do.
    Keys.onPressed: function(event) { pageKeys(event) }
    Connections {                               // nothing has the focus: the window's own item gets the keys
        target: app.Window.contentItem ? app.Window.contentItem.Keys : null
        function onPressed(event) { if (app.Window.activeFocusItem === app.Window.contentItem) app.pageKeys(event) }
    }
    function pageKeys(event) {
        if (Store.sheets > 0 || !currentPage) return
        var pageKey = event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown
        if (!pageKey && inside(app.Window.activeFocusItem, sidebar)) return
        if (currentPage.scrollKey(event)) event.accepted = true
    }

    // ---- GNOME's keyboard shortcuts (and the mouse's back button) -------------------------------
    // Sheets and menus are modal and handle their own keys (Escape closes them), so these wait.
    Shortcut {   // Ctrl+F: search settings
        sequences: [StandardKey.Find]
        enabled: Store.sheets === 0
        onActivated: {
            if (app.compact) app.sidebarOpen = true
            sidebar.focusSearch()
        }
    }
    Shortcut {   // Escape: leave search; focus goes to the field, ready for the next search
        sequence: "Escape"
        enabled: Store.sheets === 0 && app.searchText !== ""
        onActivated: {
            sidebar.focusSearch()      // first, so the page change sees focus in the sidebar and leaves it
            app.searchText = ""
            app.say(qsTr("Search cleared"))
        }
    }
    Shortcut {   // Alt+Left: back from All settings to the module's page (focus rule as for the sidebar)
        sequences: [StandardKey.Back]
        enabled: Store.sheets === 0 && !!app.currentPage && app.currentPage.backTo !== ""
        onActivated: app.go(app.currentPage.backTo)
    }
    TapHandler {
        acceptedButtons: Qt.BackButton
        enabled: Store.sheets === 0 && !!app.currentPage && app.currentPage.backTo !== ""
        onTapped: app.go(app.currentPage.backTo)
    }
    Shortcut {   // F10: the main menu, as in every GNOME app (again: close it)
        sequence: "F10"
        enabled: Store.sheets === 0
        onActivated: mainMenu.toggle(true)
    }
    // Ctrl+?: keyboard shortcuts. On a real keyboard Ctrl+Shift+/ arrives as Ctrl+? (the Shift
    // that makes the ? is used up), so this one sequence is enough; a second one would clash.
    Shortcut {
        sequence: "Ctrl+?"
        enabled: Store.sheets === 0
        onActivated: app.openSheet("shortcuts", app.Window.activeFocusItem, true)
    }
    // Ctrl+S and Ctrl+O: save your setup, load a setup (the main menu's entries; GNOME's file keys).
    Shortcut {
        sequence: "Ctrl+S"
        enabled: Store.sheets === 0
        onActivated: Store.saveSetup()
    }
    Shortcut {
        sequence: "Ctrl+O"
        enabled: Store.sheets === 0
        onActivated: { app.setupFrom = app.Window.activeFocusItem; app.setupByKeys = true; Store.chooseSetup() }
    }
    Shortcut { sequence: "Ctrl+W"; onActivated: app.closeRequested() }   // close the window
    // quit: Elite has one window. Application-wide, so it also quits while a menu, a palette or a sheet
    // is open (Qt blocks window shortcuts while any popup that Escape closes is open).
    Shortcut { sequence: "Ctrl+Q"; context: Qt.ApplicationShortcut; onActivated: app.closeRequested() }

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
                    onClicked: app.goFromPage(app.currentPage.backTo)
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
            //
            // Warm-up: the graphics driver turns the preview stages' effects (masks, glass) into
            // GPU programs the first time they are drawn, and on a brand-new install, with no
            // shader cache yet, that held the first module page's first frame for 50 to 80 ms.
            // So once the pages made ahead are ready, each stage is drawn once, under the page
            // and too faint to change a pixel, then let go: the programs stay
            // (and are cached on disk for the next start), the stages' memory doesn't. Not with
            // a screen reader on: nothing new is put in front of it.
            Loader {
                id: warmup
                objectName: "warmup"
                z: -1
                width: parent.width
                // Below half a step of 8-bit colour, so no pixel on screen changes, and above
                // Qt Quick's cut-off (0.001), under which it would not be drawn at all.
                opacity: 0.0015
                enabled: false
                active: false
                property bool done: false
                property var todo: []
                function go() {
                    if (done || pages.closing || Store.preparePages()) return
                    done = true
                    todo = ["fedora-glass", "everbar", "trayicons", "wheelguard"]
                           .filter(function(m) { return !!Store.module(m) })
                    step()
                }
                // One stage at a time, a few frames each: no frame draws more than that stage's own
                // page does when it opens.
                function step() {
                    if (!todo.length) {
                        active = false
                        giveBack.restart()
                        return
                    }
                    var m = todo.shift()
                    sourceComponent = m === "fedora-glass" ? warmFg : m === "everbar" ? warmBar
                                    : m === "trayicons" ? warmTray : warmWg
                    active = true
                    warmupNext.restart()
                }
                Timer { id: warmupNext; interval: 120; onTriggered: warmup.step() }
                Component { id: warmFg; StageFedoraGlass { width: warmup.width; Accessible.ignored: true } }
                Component { id: warmBar; StageEverbar { width: warmup.width; Accessible.ignored: true } }
                Component { id: warmTray; StageTrayIcons { width: warmup.width; Accessible.ignored: true } }
                Component { id: warmWg; StageWheelguard { width: warmup.width; Accessible.ignored: true } }
            }
            Item {
                id: pages
                objectName: "pages"
                width: parent.width
                height: parent.height
                property Item current: null
                property var made: ({})
                property var making: ({})
                property var queue: []
                property bool reader: false        // a screen reader (or another assistive tool) is on
                // The app is quitting: nothing new is started. The page still being made is finished
                // after the event loop ends (application.finish_incubation); without this, finishing it
                // started the next page in the queue, and so on, until the time ran out with one left
                // half made, and Qt warned at engine destruction.
                property bool closing: false
                Connections {
                    target: Qt.application
                    function onAboutToQuit() { pages.closing = true; pages.queue = [] }
                }
                readonly property string want: app.pageKey
                onWantChanged: show(want)
                Component.onCompleted: show(want)

                function norm(k) {
                    if (k === "overview" || k === "updates" || k === "search") return k
                    var mid = k.indexOf("all:") === 0 ? k.substring(4) : k
                    return Store.module(mid) ? k : "overview"      // a module that isn't there: the overview
                }
                function spec(k) {
                    if (k === "overview") return [overviewC, {}]
                    if (k === "updates") return [updatesC, {}]
                    if (k === "search") return [searchC, {}]
                    if (k.indexOf("all:") === 0) return [allC, { moduleId: k.substring(4) }]
                    return [moduleC, { moduleId: k }]
                }
                function adopt(k, page) {
                    page.width = Qt.binding(function() { return pages.width })
                    page.height = Qt.binding(function() { return pages.height })
                    page.navigate.connect(app.goFromPage)
                    made[k] = page
                    app.pagesMade = Object.keys(made).length
                }
                function make(k, now, queued) {
                    if (closing || made[k] || making[k]) return
                    reader = Store.preparePages()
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
                        if (queued && !closing) { if (reader) pace.restart(); else next() }
                    }
                    if (inc.status !== Component.Loading) done()
                    else inc.onStatusChanged = function() { done() }
                }
                function next() {
                    while (queue.length) {
                        var k = queue.shift()
                        if (!made[k] && !making[k]) { make(k, false, true); return }
                    }
                    warmup.go()
                }
                function show(key) {
                    var k = norm(key)
                    reader = Store.preparePages()
                    if (!made[k]) make(k, current === null, false)
                    var page = made[k]
                    if (!page) hurry.restart()
                    if (!page || page === current) return
                    var before = current
                    if (current) current.visible = false
                    page.contentY = 0
                    page.visible = true
                    current = page
                    // Focus that was on the old page (or is now hidden) goes to the new page's title.
                    var f = app.Window.activeFocusItem
                    if (before && (app.focusNext !== null || (f && !f.visible))) {
                        var byKeys = app.focusNext === true
                        app.focusNext = null
                        Qt.callLater(app.placeFocus, byKeys)
                    }
                    app.shownPage = k
                    enter.go()
                    if (k.indexOf("all:") === 0) Qt.callLater(release, k)
                }
                // Every setting of a module is the heaviest page by far (Everbar's: over
                // 6,000 items, about 70 MB): only the one opened last is kept. Going back to the
                // module and in again stays instant; another module's is made again, in the
                // background while the old page stays on screen, as the first time.
                function release(keep) {
                    for (var k in made) {
                        if (k.indexOf("all:") !== 0 || k === keep || made[k] === current) continue
                        var p = made[k]
                        delete made[k]
                        p.finishMaking()        // its rows still being made are finished first
                        p.destroy()
                        giveBack.restart()
                    }
                    app.pagesMade = Object.keys(made).length
                }
                // Memory freed by start-up's work and by a page let go goes back to the system, a
                // moment later, when the app is idle (it takes a few milliseconds).
                Timer { id: giveBack; interval: 1500; onTriggered: Store.giveBackMemory() }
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
                // With a screen reader on, the pages made ahead of time wait until the window has been
                // active for a second (the reader speaks the window then; 8 s at most), and each waits
                // a moment after the one before, so the app answers the reader in between.
                Timer { id: pace; interval: 50; onTriggered: pages.next() }
                Timer {
                    interval: 300
                    running: app.backgroundPages
                    property double started: Date.now()
                    property double activeAt: 0
                    onTriggered: {
                        if (Store.preparePages()) {
                            var now = Date.now()
                            if (!activeAt && app.Window.active) activeAt = now
                            if ((!activeAt || now - activeAt < 1000) && now - started < 8000) {
                                interval = 200
                                start()
                                return
                            }
                        }
                        var q = ["overview", "updates"]
                        for (var i = 0; i < Store.modules.length; i++) q.push(Store.modules[i].id)
                        pages.queue = q.concat(["search"])
                        pages.next()
                    }
                }
                // Page change: the new page fades in as it moves a few pixels into place. Going
                // deeper it comes from the right, going back from the left, otherwise it rises.
                // With reduced motion it only fades.
                // Interrupted (another page asked for mid-change), it carries on from where it is
                // instead of starting again: no flash to blank, no jump back to the offset.
                ParallelAnimation {
                    id: enter
                    property real o0: 0
                    property real x0: 0
                    property real y0: 0
                    function go() {
                        if (running) { stop(); o0 = pages.opacity; x0 = pages.x; y0 = pages.y }
                        else {
                            o0 = 0
                            x0 = Theme.reduceMotion ? 0 : 16 * app.navDirection
                            y0 = Theme.reduceMotion || app.navDirection !== 0 ? 0 : 8
                        }
                        start()
                    }
                    NumberAnimation { target: pages; property: "opacity"; from: enter.o0; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
                    NumberAnimation { target: pages; property: "y"; from: enter.y0; to: 0; duration: Theme.slow; easing.type: Easing.OutCubic }
                    NumberAnimation { target: pages; property: "x"; from: enter.x0; to: 0; duration: Theme.slow; easing.type: Easing.OutCubic }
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
            MoveArea {
                anchors.fill: parent
                onMoveRequested: app.moveRequested()
                onMaximizeRequested: app.maximizeRequested()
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
            // Someone who keeps the extensions that a module could take over from: the question again, whenever they like.
            Button {
                id: switchButton
                objectName: "switchButton"
                visible: app.offered !== ""
                readonly property string name: (Store.module(app.offered) || ({ name: "" })).name
                anchors.right: mainMenu.left
                anchors.rightMargin: Theme.s3
                anchors.verticalCenter: parent.verticalCenter
                iconName: "sparkles"
                text: toolbar.width < 720 * Math.max(1, app.textScale) ? name : qsTr("Switch to %1").arg(name)
                Accessible.name: qsTr("Switch to %1").arg(name)
                onClicked: app.askToSwitch(app.offered, switchButton, visualFocus)
            }
            // The main menu, at the end of the toolbar, before the window buttons (GNOME's place for it).
            MainMenu {
                id: mainMenu
                anchors.right: rightButtons.width > 0 ? rightButtons.left : parent.right
                anchors.rightMargin: rightButtons.width > 0 ? Theme.s3 : Theme.s4
                anchors.verticalCenter: parent.verticalCenter
                onPicked: function(what, byKeys) { app.menuPicked(what, byKeys) }
            }
            WindowButtons {
                id: rightButtons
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
            property var undo: null
            onAction: {
                var err = undo ? undo() : Store.restore(mid, saved)
                undo = null
                if (err) return               // Store said why in this toast, with a warning sign
                text = ""
                toast.Accessible.announce(qsTr("Undone"))
            }
            onDismissed: { text = ""; undo = null }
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
        opacity: resetAlert.visible || Store.sheets > 0 ? 1 : 0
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
            onOpenRepair: function(from, byKeys) { app.openSheet("repair", from, byKeys) }
            onOpenSame: function(from, byKeys) { app.openSheet("same", from, byKeys) }
            onOpenWhatsNew: function(from, byKeys) { app.openWhatsNew("", from, byKeys) }
            onOpenUndo: function(id, from, byKeys) { app.openUndo(id, false, from, byKeys) }
            onLoadSetup: function(from, byKeys) { app.setupFrom = from; app.setupByKeys = byKeys; Store.chooseSetup() }
            onResetSetting: function(mid, key) {
                var before = Store.value(mid, key), r = Store.row(mid, key)
                if (Store.reset(mid, key)) return     // Store said why
                Store.note(qsTr("Reset %1").arg(r ? r.title : key), function() { return Store.setValue(mid, key, before) })
            }
        }
    }
    Component {
        id: moduleC
        ModulePage {
            wallpaper: app.wallpaper
            wallpaperBlur: app.wallpaperBlur
            onAskReset: function(mid) { app.overlay = "reset:" + mid }
            onOpenTakeover: app.overlay = "takeover"
            onOpenRepair: function(from, byKeys) { app.openSheet("repair", from, byKeys) }
            onOpenUndo: function(newest, from, byKeys) { app.openUndo(moduleId, newest, from, byKeys) }
        }
    }
    Component { id: allC; AllSettingsPage { wallpaper: app.wallpaper } }
    Component {
        id: updatesC
        UpdatesPage {
            onOpenWhatsNew: function(id, from, byKeys) { app.openWhatsNew(id, from, byKeys) }
            onOpenUndo: function(id, newest, from, byKeys) { app.openUndo(id, newest, from, byKeys) }
        }
    }
    Component { id: searchC; SearchPage { query: app.searchText } }

    // ---- dialogs ----------------------------------------------------------------------------------
    // Each sheet is made when it is first opened (made), not while the window starts.
    component Later: Loader { active: false }
    function made(sheet) { sheet.active = true; return sheet.item }
    function gone(name) { if (overlay === name) overlay = "" }
    Later {
        id: takeover
        sourceComponent: TakeoverSheet {
            objectName: "takeover-sheet"
            host: app
            onClosed: {
                Store.markTakeoverSeen()        // seen, however it was closed
                app.gone("takeover")
            }
        }
    }
    Later { id: shortcuts; sourceComponent: ShortcutsSheet { host: app; onClosed: app.gone("shortcuts") } }
    Later { id: about; sourceComponent: AboutSheet { host: app; onClosed: app.gone("about") } }
    Later { id: same; sourceComponent: SameSetupSheet { host: app; onClosed: app.gone("same") } }
    Later { id: whatsNew; sourceComponent: WhatsNewSheet { host: app; onClosed: app.gone("whatsnew") } }
    Later { id: undoSheet; sourceComponent: UndoSheet { host: app; onClosed: app.gone("undo") } }
    Later {
        id: repair
        sourceComponent: RepairSheet {
            host: app
            onOpenUndo: function(id, newest) {       // the question takes this sheet's place
                var from = returnFocus, keys = returnByKeys
                close()
                app.openUndo(id, newest, from, keys)
            }
            onClosed: app.gone("repair")
        }
    }
    Later {
        id: restore
        sourceComponent: RestoreSheet {
            host: app
            onPicked: function(name) {
                // The sheet that says what going back changes takes this one's place.
                var from = returnFocus, keys = returnByKeys
                if (Store.useRestorePoint(name)) return
                close()
                app.setupFrom = from
                app.setupByKeys = keys
            }
            onClosed: app.gone("restore")
        }
    }
    // Someone still uses extensions that a module of Elite's can take over from: asked once in each run of Elite, a moment
    // after its window is there, until they answer. A sheet that is open goes first.
    Later { id: switcher; sourceComponent: SwitchSheet { host: app; onClosed: app.gone("switch") } }
    readonly property string offered: {         // until they switch, also after a no (the button in the toolbar)
        for (var i = 0; i < Store.modules.length; i++) {
            var offer = Store.status(Store.modules[i].id).offer
            if (offer && offer.answer !== "yes") return Store.modules[i].id
        }
        return ""
    }
    readonly property string question: offered !== "" && Store.status(offered).offer.answer === "" ? offered : ""
    function askToSwitch(id, from, byKeys) {
        app.asked = id
        app.made(switcher).moduleId = id
        app.openSheet("switch", from, byKeys)
    }
    property string asked: ""
    Timer {
        interval: 600
        running: app.question !== "" && app.question !== app.asked && !app.modalOpen && app.shownPage !== ""
        onTriggered: app.askToSwitch(app.question, null, false)
    }
    function openUndo(id, newest, from, byKeys) {
        var sheet = made(undoSheet)
        if (sheet.visible) return
        // One at a time: the sheet of the one at work shows how it goes, anything else waits.
        var busy = Store.undoPhase === "working" ? Store.undoResult : null
        if (busy && busy.id !== id) {
            Store.problem(qsTr("%1 is still being changed. Try again when it’s done.").arg(Store.module(busy.id).name))
            return
        }
        if (Store.updatePhase === "installing") {
            Store.problem(qsTr("Updates are still being installed. Try again when that’s done."))
            return
        }
        sheet.moduleId = id
        sheet.newest = busy ? busy.newest : newest
        openSheet("undo", from, byKeys)
    }
    // id: one module's newest releases, or "" for what the waiting update brings.
    function openWhatsNew(id, from, byKeys) { pickNews(id); openSheet("whatsnew", from, byKeys) }
    function pickNews(id) {
        var u = Store.update, ids = id ? [id] : (u.modules || []).map(function(m) { return m.id })
        if (!id && u.available && u.available !== "?") ids.unshift("elite")
        made(whatsNew).ids = ids.length ? ids : ["elite"]
        whatsNew.item.update = !id
    }
    // A setup file the bridge has read and checked: the sheet says what loading it changes.
    Later {
        id: loadSetup
        sourceComponent: LoadSetupSheet {
            host: app
            onLoaded: function(error, summary) {
                if (error && !Store.loadCanBeUndone()) return           // nothing was changed, and Store said why
                app.notify(error ? qsTr("Not everything could be set. %1").arg(error)
                           : restored ? (summary ? qsTr("Went back: %1").arg(summary) : qsTr("Went back"))
                           : summary ? qsTr("Setup loaded: %1").arg(summary) : qsTr("Setup loaded"),
                           function() { return Store.undoLoadSetup() }, error !== "")
            }
        }
    }
    Connections {
        target: Store
        function onSetupPendingChanged() {
            if (!Store.setupPending) return
            var sheet = app.made(loadSetup)
            if (sheet.visible) return
            sheet.returnTo(app.setupFrom || mainMenu, app.setupByKeys)
            sheet.open()
        }
    }
    property Item setupFrom: null
    property bool setupByKeys: false
    // The main menu's picks. A sheet it opens gives focus back to the menu's button.
    function menuPicked(what, byKeys) {
        if (what === "save-setup") { Store.saveSetup(); return }        // GNOME's file chooser asks where
        if (what === "load-setup") {
            setupFrom = mainMenu
            setupByKeys = byKeys
            Store.chooseSetup()                  // the file chooser, then the sheet
            return
        }
        if (what === "updates") {
            go("updates")
            Store.checkUpdates()                 // the Updates page shows and says how it went
            return
        }
        openSheet(what, mainMenu, byKeys)
    }
    readonly property var sheets: ({ takeover: takeover, shortcuts: shortcuts, about: about, repair: repair, restore: restore,
                                     same: same, whatsnew: whatsNew, undo: undoSheet, switch: switcher })
    function openSheet(name, from, byKeys) {
        var later = sheets[name], s = later ? made(later) : null
        if (!s || s.visible) return
        s.returnTo(from, byKeys)
        overlay = ""
        overlay = name
    }
    Alert {
        id: resetAlert
        objectName: "reset-alert"
        host: app
        property string mid: ""
        readonly property var m: Store.module(mid)
        readonly property int n: { Store.revision; return mid ? Store.changedKeys(mid).length : 0 }
        module: m
        title: m ? qsTr("Reset %1?").arg(m.name) : ""
        body: Store.plural(qsTr("%n setting(s) you changed will go back to Elite’s defaults. You can undo this right after.", "", n), n)
              + (Store.followers !== "" ? " " + qsTr("The same happens on %1.").arg(Store.followers) : "")
        confirmText: qsTr("Reset")
        onConfirmed: app.resetModule(mid)
        onClosed: if (app.overlay.indexOf("reset:") === 0) app.overlay = ""
    }
    // Every finished action says its result in words, with Undo where there is one.
    Connections {
        target: Store
        function onNote(text, undo) { app.notify(text, undo) }
        function onMessage(text, warning) { app.tell(text, warning) }      // a sentence from the bridge
        function onProblem(text) { app.notify(text, null, true) }  // a change refused or failed
    }
    // Short results that need no toast ("Search cleared"): said to the screen reader only.
    Item { id: voice; Accessible.role: Accessible.StatusBar; Accessible.name: "" }
    function say(text) { voice.Accessible.name = text; voice.Accessible.announce(text) }
    // A sentence that comes in while an Undo is offered (a module that took its time to start) goes under it:
    // in its place, it would take the Undo away.
    function tell(text, warning) {
        if (!toast.shown || toast.actionText === "") { notify(text, null, warning); return }
        if (warning) toast.warning = true
        toast.text += "\n" + text
        toast.Accessible.announce(text)
    }
    function notify(text, undo, warning) {
        toast.warning = !!warning
        toast.undo = undo || null
        toast.saved = ({})
        toast.mid = ""
        toast.actionText = undo ? qsTr("Undo") : ""
        toast.text = ""
        toast.text = text
        toast.Accessible.announce(text)
    }
    function resetModule(mid) {
        var r = Store.resetModule(mid), name = Store.module(mid).name
        toast.saved = r.saved || ({})
        toast.mid = mid
        toast.actionText = qsTr("Undo")
        toast.undo = null
        toast.warning = !!r.error
        // A setting that couldn't go back is said, never covered by "back to defaults".
        toast.text = r.error ? qsTr("Not all of %1 went back to Elite’s defaults. %2").arg(name).arg(r.error)
                             : qsTr("%1 is back to Elite’s defaults").arg(name)
        toast.Accessible.announce(toast.text)
    }
    function applyOverlay() {
        if (overlay === "whatsnew" && !made(whatsNew).ids.length) pickNews("")
        if (overlay === "undo" && !made(undoSheet).moduleId) return
        if (sheets[overlay]) made(sheets[overlay]).open()
        else if (overlay.indexOf("reset:") === 0) { resetAlert.mid = overlay.substring(6); resetAlert.open() }
    }
}
