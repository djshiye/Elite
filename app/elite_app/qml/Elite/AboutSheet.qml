import QtQuick

// "About Elite": the app's icon, name and version, its website and where to report a problem,
// the extensions it carries with who made each and its licence, and Elite's own licence,
// whose full text opens in place (no link to follow, nothing fetched). Opened from the main menu.
Sheet {
    id: sheet
    objectName: "aboutSheet"
    title: qsTr("About Elite")
    showTitle: false                         // the sheet starts with the app's own name
    maxWidth: Math.round(520 * Math.max(1, Math.min(Theme.textScale, 1.6)))   // room for large text
    description: [version.text, developer.text, about.text].join(". ")
    property bool licenceShown: false
    onClosed: licenceShown = false
    // Who made it, then its licence (SPDX). The licence's hyphens don't break, so a long one wraps
    // between its parts ("GPL-2.0-or-later" stays whole).
    function credit(m) {
        return (m.credit || "") + (m.license ? " · " + m.license.replace(/-/g, "\u2011") : "")
    }

    // ---- who we are ---------------------------------------------------------------------------
    Column {
        width: parent.width
        spacing: Theme.s1
        topPadding: Theme.s2
        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            source: "../assets/io.github.djshiye.Elite.svg"
            width: 80
            height: 80
            sourceSize: Qt.size(160, 160)
            smooth: true
            Accessible.ignored: true
        }
        Item { width: 1; height: Theme.s2 }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Elite"
            role: "title"
            Accessible.role: Accessible.Heading
        }
        Label {
            id: version
            anchors.horizontalCenter: parent.horizontalCenter
            text: qsTr("Version %1 · GNOME %2").arg(Store.appVersion).arg(Store.gnomeVersion)
            dim: true
            tabular: true
        }
        Label {
            id: developer
            objectName: "aboutDeveloper"
            anchors.horizontalCenter: parent.horizontalCenter
            text: qsTr("Made by Dino")
            dim: true
        }
        Label {
            id: about
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            topPadding: Theme.s2
            text: Theme.tidy(qsTr("%1 modules for GNOME, set up the way you like them and kept up to date, in one app.").arg(Store.capitalized(Store.count(Store.modules.length))))
            wrapMode: Text.Wrap
        }
    }
    Grid {   // side by side, or one above the other when large text needs the room
        id: links
        anchors.horizontalCenter: parent.horizontalCenter
        columns: web.implicitWidth + report.implicitWidth + spacing <= parent.width ? 2 : 1
        spacing: Theme.s2
        horizontalItemAlignment: Grid.AlignHCenter
        Button {
            id: web
            objectName: "aboutWebsite"
            text: qsTr("Website")
            iconName: "external-link"
            trailingIcon: true
            Accessible.name: qsTr("Elite’s website, opens in your browser")
            onClicked: Store.openLink(Store.websiteUrl)
        }
        Button {
            id: report
            objectName: "aboutReport"
            text: qsTr("Report a problem")
            iconName: "external-link"
            trailingIcon: true
            Accessible.name: qsTr("Report a problem, opens in your browser")
            onClicked: Store.openLink(Store.issuesUrl)
        }
    }

    // ---- what it carries ------------------------------------------------------------------------
    Column {
        width: parent.width
        spacing: Theme.s2
        Label {
            text: qsTr("Included modules")
            role: "caption"
            strong: true
            dim: true
            Accessible.role: Accessible.Heading
        }
        Card {
            width: parent.width
            height: mods.height
            Column {
                id: mods
                width: parent.width
                Repeater {
                    model: Store.modules
                    ActionRow {
                        required property var modelData
                        required property int index
                        module: modelData
                        title: modelData.name
                        subtitle: sheet.credit(modelData)
                        trailingIcon: "external-link"
                        last: index === Store.modules.length - 1
                        enabled: !!modelData.homepage
                        Accessible.name: qsTr("%1’s project page, opens in your browser").arg(modelData.name)
                        Accessible.description: subtitle
                        onClicked: Store.openLink(modelData.homepage)
                    }
                }
            }
        }
    }

    // ---- the licence --------------------------------------------------------------------------
    Column {
        width: parent.width
        spacing: Theme.s2
        Label {
            text: qsTr("Licence")
            role: "caption"
            strong: true
            dim: true
            Accessible.role: Accessible.Heading
        }
        Label {
            width: parent.width
            text: Theme.tidy(qsTr("Elite is free software under the %1. You can use, share and change it on its terms. Each module above keeps its own licence.").arg(Store.licenceName))
            wrapMode: Text.Wrap
        }
        Button {
            objectName: "aboutLicence"
            kind: "plain"
            x: -Theme.s2
            text: sheet.licenceShown ? qsTr("Hide the licence text") : qsTr("Show the licence text")
            iconName: sheet.licenceShown ? "chevron-up" : "chevron-down"
            Accessible.role: Accessible.Button
            Accessible.description: sheet.licenceShown ? qsTr("Shown below") : ""
            onClicked: sheet.licenceShown = !sheet.licenceShown
        }
        Card {
            visible: sheet.licenceShown
            width: parent.width
            height: visible ? licence.implicitHeight + 2 * Theme.s4 : 0
            Label {
                id: licence
                x: Theme.s4
                y: Theme.s4
                width: parent.width - 2 * Theme.s4
                text: Store.licenceText
                role: "caption"
                wrapMode: Text.Wrap
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("The %1").arg(Store.licenceName)
            }
        }
    }

    footer: [
        Button { kind: "primary"; text: qsTr("Close"); onClicked: sheet.close() }
    ]
}
