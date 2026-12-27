// SPDX-License-Identifier: GPL-2.0-or-later
// What a rubber band or a Shift+click selects. Free of GNOME imports.

export const band = (x1, y1, x2, y2) =>
    ({x: Math.min(x1, x2), y: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1)});

export const touches = (a, b) =>
    a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

/** The selection while dragging a band. With Ctrl the ones it touches flip, with Shift they are added. */
export function bandSelection(rects, area, before = new Set(), mode = '') {
    const result = new Set(mode ? before : []);
    for (const [id, rect] of rects) {
        if (!touches(rect, area))
            continue;
        if (mode === 'toggle' && before.has(id))
            result.delete(id);
        else
            result.add(id);
    }
    return result;
}

/** Everything from `anchor` to `target`, going down each column and then right. */
export function range(cells, anchor, target) {
    const order = [...cells].sort(([, a], [, b]) => a.col - b.col || a.row - b.row).map(([id]) => id);
    const from = order.indexOf(anchor), to = order.indexOf(target);
    if (to < 0)
        return new Set();
    if (from < 0)
        return new Set([target]);
    return new Set(order.slice(Math.min(from, to), Math.max(from, to) + 1));
}
