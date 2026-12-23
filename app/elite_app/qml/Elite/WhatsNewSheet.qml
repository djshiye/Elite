import QtQuick

// "What's new": release notes, read from each project's own page when this opens (the bridge fetches
// them; QML never touches the network). For a waiting update it shows what the update brings, module
// by module; for one module, its newest releases. The notes are drawn as plain text.
Sheet {
    id: sheet
    objectName: "whatsNewSheet"
    property var ids: []                          // module ids, or "elite"
    property bool update: false                   // the waiting update, not one module's history
    readonly property var one: ids.length === 1 ? about(ids[0]) : null
    title: one ? qsTr("What’s new in %1").arg(one.name) : qsTr("What’s new")
    subtitle: update && !one ? qsTr("In the updates that are ready for you.") : ""
    maxWidth: 580
    says: !ids.some(function(id) { return sheet.news(id).state === "loading" })     // all of it once, not as each part arrives
    description: {
        var out = []
        for (var i = 0; i < ids.length; i++) {
            var n = news(ids[i])
            if (!one) out.push(about(ids[i]).name + ".")
            if (n.state === "loading") out.push(qsTr("Getting the notes…"))
            else if (n.state === "error") out.push(n.error)
            else for (var r = 0; r < n.releases.length; r++) {
                out.push(qsTr("Version %1.").arg(n.releases[r].version))
                for (var b = 0; b < n.releases[r].blocks.length; b++) out.push(n.releases[r].blocks[b].text)
            }
        }
        return out.join(" ")
    }
    function about(id) { return id === "elite" ? { name: "Elite" } : (Store.module(id) || { name: id }) }
    function news(id) { return Store.news[id] || { state: "loading", error: "", releases: [], page: "" } }
    readonly property bool failed: ids.some(function(id) { return sheet.news(id).state === "error" })
    firstFocus: doneButton
    onAboutToShow: Store.fetchNews(ids)

    Repeater {
        model: sheet.ids
        Column {
            id: part
            required property string modelData
            required property int index
            readonly property var n: sheet.news(modelData)
            width: parent ? parent.width : 0
            spacing: Theme.s3
            Row {
                visible: sheet.one === null
                width: parent.width
                topPadding: part.index > 0 ? Theme.s3 : 0
                spacing: Theme.s3
                ModuleIcon { visible: part.modelData !== "elite"; module: Store.module(part.modelData); size: 24; anchors.verticalCenter: name.verticalCenter }
                Image {
                    visible: part.modelData === "elite"
                    source: visible ? "../assets/io.github.djshiye.Elite.svg" : ""
                    sourceSize: Qt.size(48, 48)
                    width: 24; height: 24
                    anchors.verticalCenter: name.verticalCenter
                }
                Label { id: name; text: sheet.about(part.modelData).name; strong: true; Accessible.role: Accessible.Heading }
            }
            Item {
                visible: part.n.state === "loading"
                width: parent.width
                height: visible ? 48 : 0
                Spinner { anchors.centerIn: parent; size: 20; color: Theme.fgDim }
            }
            Label {
                visible: part.n.state === "error"
                width: parent.width
                dim: true
                text: Theme.tidy(part.n.error)
            }
            Repeater {
                model: part.n.releases
                Column {
                    id: rel
                    required property var modelData
                    width: part.width
                    spacing: Theme.s2
                    Label {
                        width: parent.width
                        text: rel.modelData.version + (rel.modelData.date ? " · " + rel.modelData.date : "")
                        role: "caption"
                        strong: true
                        dim: true
                        tabular: true
                        Accessible.role: Accessible.Heading
                        Accessible.name: qsTr("Version %1, %2").arg(rel.modelData.version).arg(rel.modelData.date)
                    }
                    Card {
                        width: parent.width
                        height: notes.height + 2 * Theme.s3
                        Column {
                            id: notes
                            x: Theme.s4
                            y: Theme.s3
                            width: parent.width - 2 * Theme.s4
                            spacing: Theme.s2
                            Repeater {
                                model: rel.modelData.blocks
                                Item {
                                    id: line
                                    required property var modelData
                                    readonly property bool bullet: modelData.kind === "item"
                                    width: notes.width
                                    height: words.implicitHeight
                                    Rectangle {
                                        visible: line.bullet
                                        width: 4; height: 4; radius: 2
                                        x: 2
                                        y: Math.round(Theme.bodySize * 0.7) - 1
                                        color: Theme.fgDim
                                    }
                                    Label {
                                        id: words
                                        x: line.bullet ? Theme.s4 : 0
                                        width: parent.width - x
                                        text: line.modelData.text
                                        textFormat: Text.PlainText        // someone else's text: never markup
                                        strong: line.modelData.kind === "heading"
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    footerLeft: [
        Button {
            objectName: "whatsNewOpen"
            visible: sheet.one !== null && sheet.one !== undefined && sheet.news(sheet.ids[0]).page !== ""
            kind: "plain"
            iconName: "external-link"
            text: qsTr("Open in browser")
            onClicked: Store.openLink(sheet.news(sheet.ids[0]).page)
        }
    ]
    footer: [
        Button { visible: sheet.failed; text: qsTr("Try again"); onClicked: Store.fetchNews(sheet.ids) },
        Button { id: doneButton; objectName: "whatsNewDone"; kind: "primary"; text: qsTr("Done"); onClicked: sheet.close() }
    ]
}
