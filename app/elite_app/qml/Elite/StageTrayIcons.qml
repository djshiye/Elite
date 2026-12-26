import QtQuick
import QtQuick.Shapes
import "glyphs.js" as Glyphs

// Tray Icons preview: the end of the panel, at up to 1.5x, with the icons of the apps running now (Tray Icons'
// known-icons list) in your icon order, at the icon size, spacing, style and opacity on this page.
// App icons are stand-ins for the apps' own; module icons (Wheelguard, Clipperino, Everbar's extension menu)
// are their own.
StageFrame {
    id: st
    atRealSize: true
    Accessible.name: qsTr("Preview of the tray in your icon order")
    implicitHeight: 168
    readonly property int rev: Store.revision
    // The largest of these that shows every icon: a busy tray, big icons or a narrow window take a smaller one.
    readonly property real natural: order.length * (Number(v("icon-size")) + 2 * Number(v("icon-spacing")))
                                    + (drawer.length > 0 ? Number(v("icon-size")) * 0.8 + Number(v("icon-spacing")) : 0)
                                    + 56 + 3 * 25.4
    readonly property real zoom: [1.5, 1.25].find(function(z) { return natural * z + 16 + 10 + 12 <= width }) || 1
    readonly property string sizeText: zoom === 1 ? qsTr("Preview at real size, in your icon order.")
                                                  : qsTr("Preview at %1x, in your icon order.").arg(zoom)
    function v(k) { rev; return Store.value("trayicons", k) }
    function g(k) { rev; return Store.value("fedora-glass", k) }
    moduleId: "trayicons"
    readonly property bool on: running
    readonly property real iconSize: Number(v("icon-size")) * zoom
    readonly property real spacing: Number(v("icon-spacing")) * zoom
    readonly property string style: String(v("icon-style"))
    readonly property real iconOpacity: Number(v("icon-opacity")) / 100
    readonly property bool pill: v("group-style") === "glass"
    readonly property real ph: 44 * zoom
    // The icons in the panel now, in the order Tray Icons puts them: your icon order first, then the
    // rest in the order its known-icons list keeps. Only apps that are running have an icon; hidden
    // icons are left out, and icons in the drawer wait behind its arrow.
    readonly property var live: {
        rev
        var out = []
        for (var i = 0; i < Store.knownIcons.length; i++) if (Store.knownIcons[i].active) out.push(Store.knownIcons[i].key)
        return out
    }
    readonly property var placed: {
        var o = v("icon-order") || [], hidden = v("hidden-icons") || [], out = [], i
        for (i = 0; i < o.length; i++) if (live.indexOf(o[i]) >= 0 && hidden.indexOf(o[i]) < 0) out.push(o[i])
        for (i = 0; i < live.length; i++) if (out.indexOf(live[i]) < 0 && hidden.indexOf(live[i]) < 0) out.push(live[i])
        return out
    }
    readonly property var drawer: { var c = v("collapsed-icons") || []; return placed.filter(function(k) { return c.indexOf(k) >= 0 }) }
    readonly property var order: { var c = v("collapsed-icons") || []; return placed.filter(function(k) { return c.indexOf(k) < 0 }) }
    function info(key) { return Store.knownIcon(key) }
    // Apps whose icon name the icon theme lacks (some send their own picture instead) get a stand-in.
    readonly property int standIns: {
        var n = 0
        for (var i = 0; i < order.length; i++) {
            var k = info(order[i])
            if (!k.module && String(Store.iconSource(k.iconName)) === "") n++
        }
        return n
    }
    onText: standIns === 0 ? sizeText
          : standIns === order.length ? sizeText + " " + qsTr("Your icon theme has none of these apps’ icons, so stand-ins show.")
          : sizeText + " " + qsTr("Icons your theme doesn’t have show as stand-ins.")
    offText: qsTr("Tray Icons is off, so apps’ status icons don’t show in the panel.")

    Glass {
        id: bar
        backdrop: st.wallpaperItem
        width: st.width
        height: st.ph
        y: st.implicitHeight - height
        r: 0
        frost: Number(st.g("frost"))
        tint: st.g("tint")
        tintStrength: Number(st.g("tint_strength"))
        rim: Number(st.g("highlight"))
        solid: Store.status("fedora-glass").state !== "on"
    }

    Item {
        width: st.width
        height: st.ph
        y: bar.y
        Row {
            id: sys
            anchors.right: parent.right
            anchors.rightMargin: 16
            height: parent.height
            Text {
                width: 56 * st.zoom
                height: parent.height
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: "14:32"
                color: "#f4f5f9"
                font.family: Theme.fontFamily
                font.pixelSize: 14 * st.zoom
                font.weight: Theme.semibold
                font.features: { "tnum": 1 }
            }
            Repeater {
                model: ["wifi", "volume-2", "battery-full"]
                Item {
                    required property string modelData
                    width: Math.round(25.4 * st.zoom); height: sys.height
                    Icon { anchors.centerIn: parent; name: modelData; size: 16 * st.zoom; color: "#e6f4f5f9"; weight: 2 }
                }
            }
        }
        Rectangle {   // the glass pill behind the tray
            visible: st.on && st.pill
            anchors.right: tray.right
            anchors.rightMargin: -6
            anchors.verticalCenter: parent.verticalCenter
            width: tray.width + 12
            height: st.iconSize + 2 * st.spacing + 6
            radius: height / 2
            color: "#24ffffff"
            border.width: Theme.hairline
            border.color: "#33ffffff"
        }
        Row {
            id: tray
            objectName: "trayPreviewIcons"
            visible: st.on
            anchors.right: sys.left
            anchors.rightMargin: 10
            height: parent.height
            Item {   // the drawer's arrow, when icons wait behind it
                visible: st.drawer.length > 0
                width: st.iconSize * 0.8 + st.spacing
                height: tray.height
                Icon { anchors.centerIn: parent; name: "chevron-left"; size: st.iconSize * 0.72; weight: 2.2; color: "#e6f4f5f9" }
            }
            Repeater {
                model: st.order
                Item {
                    id: ti
                    required property string modelData
                    required property int index
                    readonly property var known: st.info(modelData)
                    readonly property string mod: known.module ? known.module.id : ""
                    readonly property var standIn: Store.standIns[known.iconName]
                    width: st.iconSize + 2 * st.spacing
                    height: tray.height
                    opacity: st.iconOpacity
                    AppIcon {
                        visible: ti.mod === ""
                        anchors.centerIn: parent
                        iconName: ti.known.iconName
                        standIn: ti.standIn
                        size: st.iconSize
                        tint: st.style
                    }
                    Shape {
                        id: mg
                        visible: ti.mod !== ""
                        readonly property real s: st.iconSize * 0.95
                        readonly property var gl: ti.mod !== "" ? Glyphs.modules[ti.mod] : null
                        width: s; height: s
                        anchors.centerIn: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            fillColor: "#f4f5f9"; strokeColor: "transparent"
                            scale: Qt.size(mg.s / 24, mg.s / 24)
                            PathSvg { path: mg.gl ? mg.gl.white : "" }
                        }
                        ShapePath {
                            fillColor: "#f4f5f9"; strokeColor: "transparent"; fillRule: ShapePath.OddEvenFill
                            scale: Qt.size(mg.s / 24, mg.s / 24)
                            PathSvg { path: mg.gl ? mg.gl.white_evenodd : "" }
                        }
                    }
                }
            }
        }
        // The tooltip of one icon, as Tray Icons shows it on hover: only while "App names on hover"
        // is pointed at or focused, so it never reads as stuck.
        Rectangle {
            readonly property int idx: st.order.indexOf("ext:wheelguard@djshiye.github.io")
            readonly property real cell: st.iconSize + 2 * st.spacing
            opacity: st.on && !!st.v("show-tooltips") && idx >= 0 && Store.pointedSetting === "trayicons:show-tooltips" ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.fast } }
            width: tipText.implicitWidth + 14 * st.zoom
            height: 26 * st.zoom
            radius: 7 * st.zoom
            x: Math.max(8, Math.min(st.width - width - 8, tray.x + idx * cell + cell / 2 - width / 2))
            y: -height - 6 * st.zoom
            color: Theme.alpha("#1e2025", 0.94)
            border.width: Theme.hairline
            border.color: "#2effffff"
            Text {
                id: tipText
                anchors.centerIn: parent
                text: "Wheelguard"
                color: "#f4f5f9"
                font.family: Theme.fontFamily
                font.pixelSize: 12 * st.zoom
            }
        }
    }
}
