// SPDX-License-Identifier: GPL-2.0-or-later
// How big a window's picture is. No GNOME imports.

/**
 * window: {width, height}.
 * o: {size (how high the pictures are; with the bar at the side, how wide), vertical (the bar is at the side),
 *     ratio: [x, y], fixedX, fixedY}
 * Without fixedX the frame is as wide as the picture; the same with fixedY and its height.
 * Returns {scale, width, height (the frame), x, y, pictureWidth, pictureHeight (the picture in it)}.
 */
export function fitPreview(window, o) {
    const [x, y] = o.ratio;
    const full = o.vertical ? {width: o.size, height: Math.round(o.size * y / x)}
        : {width: Math.round(o.size * x / y), height: o.size};
    const w = Math.max(1, window.width), h = Math.max(1, window.height);
    // Never bigger than the window itself.
    const scale = Math.min(1, full.width / w, full.height / h);
    const pictureWidth = Math.max(1, Math.round(w * scale)), pictureHeight = Math.max(1, Math.round(h * scale));
    const least = Math.round(full.width * 0.45);     // room for the name and the close button
    const width = o.fixedX ? full.width : Math.max(least, pictureWidth);
    const height = o.fixedY ? full.height : pictureHeight;
    return {
        scale, width, height, pictureWidth, pictureHeight,
        x: Math.round((width - pictureWidth) / 2), y: Math.round((height - pictureHeight) / 2),
    };
}
