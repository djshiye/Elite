import QtQuick

// "Keyboard shortcuts": every key the app answers to, in three groups, with key caps. Opened from
// the main menu or with Ctrl+? (GNOME's key for it). Nothing here takes focus but Close, so a screen reader reads
// all of them as the sheet opens, each one as "what it does: the keys".
Sheet {
    id: sheet
    objectName: "shortcutsSheet"
    title: qsTr("Keyboard shortcuts")
    maxWidth: Math.round(520 * Math.max(1, Math.min(Theme.textScale, 1.6)))   // room for large text
    description: groups.map(function(g) {
        return g.title + ". " + g.rows.map(function(r) { return r[0] + ": " + spoken(r[1]) + "." }).join(" ")
    }).join(" ")
    // A reader says "up", not "upwards arrow", and nothing at all for some of the signs.
    readonly property var signs: ({ "↑": qsTr("Up"), "↓": qsTr("Down"), "←": qsTr("Left"), "?": qsTr("Question mark") })
    // [what it does, [one or more key combinations, each a list of key caps]]
    readonly property var groups: [
        { title: qsTr("Anywhere"), rows: [
            [qsTr("Search settings"), [[qsTr("Ctrl"), "F"]]],
            [qsTr("Open the main menu"), [["F10"]]],
            [qsTr("Save your setup to a file"), [[qsTr("Ctrl"), "S"]]],
            [qsTr("Load a setup from a file"), [[qsTr("Ctrl"), "O"]]],
            [qsTr("Show keyboard shortcuts"), [[qsTr("Ctrl"), "?"]]],
            [qsTr("Close the window"), [[qsTr("Ctrl"), "W"]]],
            [qsTr("Quit Elite"), [[qsTr("Ctrl"), "Q"]]]
        ] },
        { title: qsTr("Moving around"), rows: [
            [qsTr("Next or previous control"), [[qsTr("Tab")], [qsTr("Shift"), qsTr("Tab")]]],
            [qsTr("Scroll the page"), [["↑"], ["↓"]]],
            [qsTr("Scroll one screen"), [[qsTr("Page Up")], [qsTr("Page Down")]]],
            [qsTr("Start or end of the page"), [[qsTr("Home")], [qsTr("End")]]],
            [qsTr("Back from All settings (or the mouse’s back button)"), [[qsTr("Alt"), "←"]]],
            [qsTr("Leave the search, or close a sheet or menu"), [[qsTr("Esc")]]]
        ] },
        { title: qsTr("In lists"), rows: [
            [qsTr("Move the selected item up or down"), [[qsTr("Alt"), "↑"], [qsTr("Alt"), "↓"]]],
            [qsTr("Remove the selected item"), [[qsTr("Delete")]]]
        ] }
    ]
    function spoken(combos) {
        return combos.map(function(c) { return c.map(function(k) { return sheet.signs[k] || k }).join("+") }).join(qsTr(" or "))
    }

    Repeater {
        model: sheet.groups
        Column {
            id: group
            required property var modelData
            width: parent.width
            spacing: Theme.s2
            Label {
                text: group.modelData.title
                role: "caption"
                strong: true
                dim: true
                Accessible.role: Accessible.Heading
            }
            Card {
                width: parent.width
                height: rowsCol.height
                Column {
                    id: rowsCol
                    width: parent.width
                    Repeater {
                        model: group.modelData.rows
                        Item {
                            id: row
                            required property var modelData
                            required property int index
                            width: rowsCol.width
                            height: Math.max(44, what.implicitHeight + 2 * Theme.s2, caps.height + 2 * Theme.s2)
                            Accessible.role: Accessible.StaticText
                            Accessible.name: row.modelData[0] + ": " + sheet.spoken(row.modelData[1])
                            Rectangle {   // hairline between rows
                                visible: row.index > 0
                                x: Theme.s4
                                width: parent.width - 2 * Theme.s4
                                height: Theme.hairline
                                color: Theme.divider
                            }
                            Label {
                                id: what
                                x: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 2 * Theme.s4 - caps.width - Theme.s4
                                text: row.modelData[0]
                                wrapMode: Text.Wrap
                                Accessible.ignored: true
                            }
                            Row {
                                id: caps
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.s4
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: Theme.s2
                                Repeater {
                                    model: row.modelData[1]
                                    Row {
                                        id: combo
                                        required property var modelData
                                        required property int index
                                        spacing: Theme.s1
                                        Label {   // "or" between two combinations
                                            visible: combo.index > 0
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: qsTr("or")
                                            role: "caption"
                                            dim: true
                                            rightPadding: Theme.s1
                                            Accessible.ignored: true
                                        }
                                        Repeater {
                                            model: combo.modelData
                                            Keycap { required property var modelData; text: modelData }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    footer: [
        Button { kind: "primary"; text: qsTr("Close"); onClicked: sheet.close() }
    ]
}
