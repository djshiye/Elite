import QtQuick
import QtQuick.Effects

// "Switch Dash to Panel to Everbar?": asked once, when Elite opens, of someone who still uses extensions that one of
// Elite's modules can take over from. Nothing changes before the answer. No is kept: the module's page offers it from
// then on. Closed without an answer (Escape), it comes back the next time Elite opens.
Sheet {
    id: sheet
    objectName: "switchSheet"
    property string moduleId: ""
    maxWidth: 560
    says: false                                 // onLaterChanged does
    readonly property string name: (Store.module(moduleId) || ({ name: "" })).name
    // The question as it was asked: once it is answered, it is gone from the module's status.
    property var names: []
    property bool later: false                  // a yes that waits for the next login
    readonly property string old: names.indexOf("Dash to Panel") >= 0 ? "Dash to Panel" : names.length === 1 ? names[0] : ""
    readonly property string listed: names.length < 2 ? names.join("")
        : qsTr("%1 and %2").arg(names.slice(0, -1).join(", ")).arg(names[names.length - 1])
    title: later ? qsTr("%1 takes over when you log in again").arg(name)
         : old !== "" ? qsTr("Switch %1 to %2?").arg(old).arg(name) : qsTr("Switch to %1?").arg(name)
    subtitle: later ? qsTr("Until then, everything stays as it is. Log out now, or whenever it suits you.")
                    : qsTr("Our own panel, written from scratch for GNOME: one polished bar with your apps, live window previews and system menus.")
    readonly property var steps: [
        ["sparkles", names.length > 1 ? qsTr("One instead of %1").arg(Store.count(names.length).toLowerCase()) : qsTr("More in one"),
         names.length > 1 ? qsTr("It takes over from %1, and each part has its own switch.").arg(listed)
                          : qsTr("The panel, desktop tweaks, window memory and an extension menu, each with its own switch.")],
        ["layout-panel-left", qsTr("More than you had before"), qsTr("Snap windows into corners and zones. A system monitor, keep awake and desktop icons are there when you want them.")],
        ["sliders-horizontal", qsTr("Your settings move with you"), qsTr("What you had turned off stays off.")],
        ["package", names.length > 1 ? qsTr("The old extensions go") : qsTr("The old extension goes"),
         names.length > 1 ? qsTr("They turn off when you switch and are removed at your next login. Elite keeps a copy of each, in case you want one back.")
                          : qsTr("It turns off when you switch and is removed at your next login. Elite keeps a copy, in case you want it back.")]
    ]
    description: [subtitle].concat(later ? [] : steps.map(function(s) { return s[1] + ". " + s[2] }), later ? [] : [keepNote.text]).join(" ")
    firstFocus: later ? logOutButton : goButton
    onLaterChanged: if (later && opened) Qt.callLater(function() {
        sheet.contentItem.Accessible.announce(sheet.title + ". " + sheet.subtitle)
        logOutButton.forceActiveFocus(Qt.TabFocusReason)
    })
    onAboutToShow: { later = false; names = (Store.status(moduleId).offer || ({ names: [] })).names }
    function go() {
        if (Store.setEnabled(moduleId, true)) return        // Store said why
        if (Store.status(moduleId).offer) later = true
        else close()
    }

    Item {   // what it looks like
        id: picture
        objectName: "switchPicture"
        visible: !sheet.later && sheet.moduleId === "everbar"
        width: parent.width
        height: Math.round(width * 402 / 1040)
        Accessible.role: Accessible.Graphic
        Accessible.name: qsTr("Everbar along the bottom of the screen, with live previews of two windows")
        Image {
            id: shot
            anchors.fill: parent
            source: picture.visible ? "../assets/everbar-" + (Theme.dark ? "dark" : "light") + ".jpg" : ""
            sourceSize.width: 1040
            smooth: true
            mipmap: true
            visible: false
        }
        Rectangle { id: rounded; anchors.fill: parent; radius: Theme.radiusCard; visible: false; layer.enabled: true }
        MultiEffect { anchors.fill: parent; source: shot; autoPaddingEnabled: false; maskEnabled: true; maskSource: rounded; maskThresholdMin: 0.5; maskSpreadAtMin: 1 }
        Rectangle { anchors.fill: parent; radius: Theme.radiusCard; color: "transparent"; border.width: Theme.hairline; border.color: Theme.glassEdge }
    }

    Column {
        objectName: "switchFacts"
        visible: !sheet.later
        width: parent.width
        spacing: Theme.s3
        Repeater {
            model: sheet.steps
            Item {
                id: step
                required property var modelData
                width: parent.width
                height: words.height
                Icon {
                    x: Theme.s1
                    y: Math.round((Theme.lineHeight(Theme.bodySize) - height) / 2)
                    name: step.modelData[0]
                    size: 18
                    color: Theme.accentText
                }
                Column {
                    id: words
                    x: 18 + Theme.s1 + Theme.s3
                    width: parent.width - x
                    Label { width: parent.width; text: step.modelData[1]; strong: true }
                    Label { width: parent.width; text: Theme.tidy(step.modelData[2]); dim: true }
                }
            }
        }
    }
    Label {
        id: keepNote
        objectName: "switchKeepNote"
        visible: !sheet.later
        width: parent.width
        role: "caption"
        dim: true
        text: Theme.tidy(sheet.names.length > 1
            ? qsTr("Would you rather keep them? They go on working as they are, but Elite no longer has pages for them. You can switch any time on %1’s page.").arg(sheet.name)
            : qsTr("Would you rather keep it? It goes on working as it is, but Elite no longer has a page for it. You can switch any time on %1’s page.").arg(sheet.name))
    }

    footer: [
        Button {
            objectName: "switchKeep"
            visible: !sheet.later
            text: sheet.names.length === 1 ? qsTr("Keep %1").arg(sheet.old) : qsTr("Keep what I have")
            onClicked: { if (!Store.keepOld(sheet.moduleId)) sheet.close() }
        },
        Button {
            id: goButton
            objectName: "switchGo"
            visible: !sheet.later
            kind: "primary"
            text: qsTr("Switch to %1").arg(sheet.name)
            onClicked: sheet.go()
        },
        Button {
            objectName: "switchLater"
            visible: sheet.later
            text: qsTr("Later")
            onClicked: sheet.close()
        },
        Button {
            id: logOutButton
            objectName: "switchLogOut"
            visible: sheet.later
            kind: "primary"
            text: qsTr("Log out…")
            iconName: "log-out"
            onClicked: { sheet.close(); Store.logOut() }
        }
    ]
}
