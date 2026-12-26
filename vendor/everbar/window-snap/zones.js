// SPDX-License-Identifier: GPL-2.0-or-later
// Where windows snap to. Free of GNOME imports, so the tests run it on its own.

/** Each zone as [x, y, width, height], in twelfths of the screen. */
export const LAYOUTS = {
    quarters: [[0, 0, 6, 6], [6, 0, 6, 6], [0, 6, 6, 6], [6, 6, 6, 6]],
    halves: [[0, 0, 6, 12], [6, 0, 6, 12]],
    thirds: [[0, 0, 4, 12], [4, 0, 4, 12], [8, 0, 4, 12]],
    'wide-middle': [[0, 0, 3, 12], [3, 0, 6, 12], [9, 0, 3, 12]],
    'main-and-two': [[0, 0, 8, 12], [8, 0, 4, 6], [8, 6, 4, 6]],
    'two-thirds': [[0, 0, 8, 12], [8, 0, 4, 12]],
};
export const CORNERS = {
    'top-left': [0, 0, 6, 6], 'top-right': [6, 0, 6, 6], 'bottom-left': [0, 6, 6, 6], 'bottom-right': [6, 6, 6, 6],
};

/** The zones of a layout for a screen. On one that stands upright they lie on their side. */
export function zonesOf(name, area) {
    const zones = LAYOUTS[name] ?? LAYOUTS.quarters;
    return area.height > area.width ? zones.map(([x, y, w, h]) => [y, x, h, w]) : zones;
}

/** A zone in pixels, with `gap` pixels around and between windows. */
export function rectOf([x, y, w, h], area, gap = 0) {
    const along = (start, size, from, length) => {
        const a = Math.round((length - gap) * start / 12) + gap;
        const b = Math.round((length - gap) * (start + size) / 12);
        return [from + a, b - a];
    };
    const [left, width] = along(x, w, area.x, area.width);
    const [top, height] = along(y, h, area.y, area.height);
    return {x: left, y: top, width, height};
}

/** The index of the zone under a point, or -1 outside the area. */
export function zoneAt(zones, area, px, py) {
    const x = (px - area.x) * 12 / area.width, y = (py - area.y) * 12 / area.height;
    return zones.findIndex(([zx, zy, w, h]) => x >= zx && x < zx + w && y >= zy && y < zy + h);
}

const REACH = 24;           // how near the edge of the screen, in pixels
const PART = 0.2;           // how much of an edge belongs to its corner

/** The corner a dragged window is held at, or null. The rest of each edge is GNOME's: halves, and maximise. */
export function cornerAt(monitor, px, py, reach = REACH) {
    const left = px - monitor.x, right = monitor.x + monitor.width - 1 - px;
    const top = py - monitor.y, bottom = monitor.y + monitor.height - 1 - py;
    if (Math.min(left, right, top, bottom) < 0)
        return null;
    const nearSide = Math.min(left, right) < reach, nearEnd = Math.min(top, bottom) < reach;
    const inSide = Math.min(left, right) < monitor.width * PART / 2, inEnd = Math.min(top, bottom) < monitor.height * PART;
    if (!(nearSide && inEnd) && !(nearEnd && inSide))
        return null;
    return `${top < bottom ? 'top' : 'bottom'}-${left < right ? 'left' : 'right'}`;
}

export const isSame = (a, b, slack = 0) => ['x', 'y', 'width', 'height'].every(k => Math.abs(a[k] - b[k]) <= slack);

/** The next zone for a window, forwards (1) or backwards (-1). A window that is in none goes to the first or last. */
export function nextZone(rects, now, step) {
    const at = rects.findIndex(rect => isSame(rect, now, 2));
    if (at < 0)
        return step > 0 ? 0 : rects.length - 1;
    return (at + step + rects.length) % rects.length;
}

/** Where a window has to be so that all of it, or else its start, is on the screen. */
export function keptIn({x, y, width, height}, area) {
    return {
        x: Math.max(area.x, Math.min(x, area.x + area.width - width)),
        y: Math.max(area.y, Math.min(y, area.y + area.height - height)),
    };
}

/** Where a window of its old size goes when it is pulled out of a zone at `px, py`: under the pointer, as before. */
export function pulledOut(now, old, px, py, area) {
    const share = now.width ? (px - now.x) / now.width : 0.5;
    const width = Math.min(old.width, area.width), height = Math.min(old.height, area.height);
    return {
        x: Math.round(px - width * Math.min(1, Math.max(0, share))),
        y: Math.max(area.y, Math.min(now.y, area.y + area.height - 40)), width, height,
    };
}
