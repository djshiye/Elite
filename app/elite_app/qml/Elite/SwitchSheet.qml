import QtQuick
import QtQuick.Effects

// "Switch Dash to Panel to Everbar?": asked when Elite opens, of someone who still uses extensions that one of
// Elite's modules can take over from. Nothing changes before the answer. No is kept: a button in the
// toolbar opens this again, and the module's page offers it too. Closed without an answer (Escape), it comes back the next time Elite opens.
Sheet {
    id: sheet
    objectName: "switchSheet"
    property string moduleId: ""
    maxWidth: 560
    says: false                                 // onLaterChanged does
    readonly property string name: (Store.module(moduleId) || ({ name: "" })).name
    // The question as it was asked: once it is answered, it is gone from the module's status.
    property var names: []
    property var packages: []                    // those installed for everyone: Elite only turns them off
    property bool later: false                  // a yes that waits for the next login
    readonly property string old: names.indexOf("Dash to Panel") >= 0 ? "Dash to Panel" : names.length === 1 ? names[0] : ""
    readonly property string listed: names.length < 2 ? names.join("")
        : qsTr("%1 and %2").arg(names.slice(0, -1).join(", ")).arg(names[names.length - 1])
    title: later ? qsTr("%1 takes over when you log in again").arg(name)
         : old !== "" ? qsTr("Switch %1 to %2?").arg(old).arg(name) : qsTr("Switch to %1?").arg(name)
    subtitle: later ? qsTr("Until then, everything stays as it is. Log out now, or whenever it suits you.")
                    : qsTr("Our own panel: one polished bar, written from scratch for GNOME.")
    readonly property var steps: [
        ["sparkles", names.length > 1 ? qsTr("One instead of %1").arg(Store.count(names.length).toLowerCase()) : qsTr("More in one"),
         names.length > 1 ? qsTr("It takes over from %1, and each part has its own switch.").arg(listed)
                          : qsTr("The panel, desktop tweaks, window memory and an extension menu, each with its own switch.")],
        ["layout-panel-left", qsTr("More than you had before"), qsTr("Snap windows into corners and zones. A system monitor, keep awake and desktop icons are there when you want them.")],
        ["sliders-horizontal", qsTr("Your settings move with you"),
         names.length > 1 ? qsTr("What you had off stays off. The old extensions are removed for good at your next login. If you miss one, extensions.gnome.org has it.")
                          : qsTr("The old extension is removed for good at your next login. If you miss it, extensions.gnome.org has it.")]
    ]
    description: [subtitle].concat(later ? [] : steps.map(function(s) { return s[1] + ". " + s[2] }), later ? [] : [keepNote.head + ". " + keepNote.text],
                                       later || !packages.length ? [] : [packageNote.head + ". " + packageNote.text].concat(packageNote.commands)).join(" ")
    firstFocus: later ? logOutButton : goButton
    onLaterChanged: if (later && opened) Qt.callLater(function() {
        sheet.contentItem.Accessible.announce(sheet.title + ". " + sheet.subtitle)
        logOutButton.forceActiveFocus(Qt.TabFocusReason)
    })
    onAboutToShow: {
        var offer = Store.status(moduleId).offer || ({ names: [] })
        later = false
        names = offer.names
        packages = offer.packages || []
    }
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
        height: Math.round(width * 323 / 1040)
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
    Card {   // what a no means, as plain to see as what a yes does
        id: keepNote
        objectName: "switchKeepNote"
        visible: !sheet.later
        width: parent.width
        height: keepWords.height + 2 * Theme.s3
        readonly property string head: sheet.names.length > 1 ? qsTr("If you keep what you have") : qsTr("If you keep %1").arg(sheet.old)
        readonly property string text: sheet.names.length > 1
            ? qsTr("Your old extensions go on working, but without settings pages in Elite. A button at the top lets you switch later.")
            : qsTr("It goes on working, but without a settings page in Elite. A button at the top of Elite lets you switch later.")
        Icon {
            x: Theme.s3
            y: Theme.s3 + Math.round((Theme.lineHeight(Theme.bodySize) - height) / 2)
            name: "info"
            size: 18
            color: Theme.fgDim
        }
        Column {
            id: keepWords
            x: 18 + 2 * Theme.s3
            y: Theme.s3
            width: parent.width - x - Theme.s3
            Label { width: parent.width; text: keepNote.head; strong: true }
            Label { width: parent.width; text: Theme.tidy(keepNote.text); dim: true }
        }
    }
    Card {   // a system package belongs to everyone on the computer, so removing it is theirs to do
        id: packageNote
        objectName: "switchPackageNote"
        visible: !sheet.later && sheet.packages.length > 0
        width: parent.width
        height: packageWords.height + 2 * Theme.s3
        readonly property var listed: sheet.packages.map(function(p) { return p.name })
        readonly property var commands: sheet.packages.map(function(p) { return p.command }).filter(function(c) { return c !== "" })
        readonly property string head: listed.length < 2 ? qsTr("%1 is installed for everyone on this computer").arg(listed.join(""))
            : qsTr("%1 and %2 are installed for everyone on this computer").arg(listed.slice(0, -1).join(", ")).arg(listed[listed.length - 1])
        readonly property string text: commands.length ? qsTr("If you switch, Elite only turns that copy off. To remove it as well, type this in a terminal:")
                                                       : qsTr("If you switch, Elite only turns that copy off.")
        Icon {
            x: Theme.s3
            y: Theme.s3 + Math.round((Theme.lineHeight(Theme.bodySize) - height) / 2)
            name: "package"
            size: 18
            color: Theme.fgDim
        }
        Column {
            id: packageWords
            x: 18 + 2 * Theme.s3
            y: Theme.s3
            width: parent.width - x - Theme.s3
            Label { width: parent.width; text: packageNote.head; strong: true }
            Label { width: parent.width; text: Theme.tidy(packageNote.text); dim: true }
            TextEdit {   // selectable, so it can be copied
                objectName: "switchPackageCommands"
                visible: text !== ""
                width: parent.width
                readOnly: true
                selectByMouse: true
                activeFocusOnTab: false
                textFormat: TextEdit.PlainText
                text: packageNote.commands.join("\n")
                wrapMode: TextEdit.WrapAnywhere
                font.family: Theme.monoFamily
                font.pixelSize: Theme.captionSize
                color: Theme.fg
                selectionColor: Theme.selectionWash
                selectedTextColor: Theme.fg
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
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
