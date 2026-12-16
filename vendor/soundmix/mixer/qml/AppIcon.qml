// SPDX-License-Identifier: Apache-2.0
// An app's icon, with a friendly coloured initial when the icon theme has
// nothing for it. The icon file is found on the Rust side (src/icons.rs).
import QtQuick

Item {
    id: root

    property url source: ""
    property string appName: ""
    implicitWidth: 48
    implicitHeight: 48

    readonly property bool found: themed.status === Image.Ready

    Image {
        id: themed
        anchors.fill: parent
        source: root.source
        // Sharp on high-resolution displays, for bitmaps and vectors alike.
        sourceSize: Qt.size(Math.round(root.width * Screen.devicePixelRatio),
                            Math.round(root.height * Screen.devicePixelRatio))
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        visible: root.found
    }

    Rectangle {
        anchors.fill: parent
        visible: !root.found
        radius: width * 0.28
        // A stable, pleasant colour per app name.
        color: {
            let hash = 0;
            for (let i = 0; i < root.appName.length; i++)
                hash = (hash * 31 + root.appName.charCodeAt(i)) % 360;
            return Qt.hsla(hash / 360, 0.55, 0.52, 1);
        }

        Text {
            anchors.centerIn: parent
            text: root.appName.length > 0 ? root.appName.charAt(0).toUpperCase() : "♪"
            color: "white"
            font.pixelSize: parent.height * 0.5
            font.weight: Font.DemiBold
        }
    }
}
