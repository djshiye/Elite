// SPDX-License-Identifier: Apache-2.0
// Small monochrome speaker glyphs, drawn as vectors so they stay sharp at any
// scale and take the theme's colour without needing an icon theme.
import QtQuick

Item {
    id: glyph

    property string name: "volume-high" // volume-high · volume-low · volume-muted · speakers
    property color color: "white"
    implicitWidth: 16
    implicitHeight: 16

    onNameChanged: canvas.requestPaint()
    onColorChanged: canvas.requestPaint()

    Canvas {
        id: canvas
        anchors.fill: parent
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()

        // All shapes are designed on a 16 × 16 grid.
        onPaint: {
            const ctx = getContext("2d");
            ctx.reset();
            const scale = Math.min(width, height) / 16;
            ctx.translate((width - 16 * scale) / 2, (height - 16 * scale) / 2);
            ctx.scale(scale, scale);
            ctx.fillStyle = glyph.color;
            ctx.strokeStyle = glyph.color;
            ctx.lineWidth = 1.5;
            ctx.lineCap = "round";
            ctx.fillRule = Qt.OddEvenFill;

            const stroke = path => {
                ctx.path = path;
                ctx.stroke();
            };

            // Speaker body
            ctx.path = glyph.name === "speakers"
                ? "M4 1h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2zm4 6.2a2.9 2.9 0 1 0 0 5.8 2.9 2.9 0 0 0 0-5.8zm0-4.4a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6z"
                : "M1.5 5.5h2.4L7.4 2.3c.4-.3.9 0 .9.5v10.4c0 .5-.5.8-.9.5L3.9 10.5H1.5a.5.5 0 0 1-.5-.5V6c0-.3.2-.5.5-.5z";
            ctx.fill();

            if (glyph.name === "volume-high" || glyph.name === "volume-low")
                stroke("M10.4 5.7a3.2 3.2 0 0 1 0 4.6"); // inner wave
            if (glyph.name === "volume-high")
                stroke("M12.4 3.6a6.2 6.2 0 0 1 0 8.8"); // outer wave
            if (glyph.name === "volume-muted")
                stroke("M10.6 6l4 4M14.6 6l-4 4"); // cross
        }
    }
}
