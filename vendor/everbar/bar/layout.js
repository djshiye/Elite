// SPDX-License-Identifier: GPL-2.0-or-later
// Where the bar and the things on it go. Pure numbers, no GNOME imports, so the tests run it alone.

export const OPPOSITE = {TOP: 'BOTTOM', BOTTOM: 'TOP', LEFT: 'RIGHT', RIGHT: 'LEFT'};
export const isVertical = edge => edge === 'LEFT' || edge === 'RIGHT';

/**
 * The strip of the screen a bar owns, and the bar inside it.
 *
 * o: {edge, size, length (percent, or -1: as long as its content), content (natural length),
 *     anchor, along (margin at the bar's ends), across (margin at its long sides),
 *     above (what another bar takes at the top of the screen)}, all in stage pixels.
 * Returns {strip: {x, y, width, height}, bar: {x, y, width, height} (inside the strip)}.
 */
export function placeBar(monitor, o) {
    const vertical = isVertical(o.edge);
    const full = vertical ? monitor.height : monitor.width;
    const above = o.above ?? 0;
    const over = o.edge === 'TOP' ? above : 0, before = vertical ? above : 0;
    const thick = Math.min(o.size + 2 * o.across + over, vertical ? monitor.width : monitor.height);
    const room = Math.max(1, full - 2 * o.along - before);
    const wanted = o.length === -1 ? Math.ceil(o.content ?? room) : Math.round(room * o.length / 100);
    const long = Math.max(1, Math.min(room, wanted));
    const free = room - long;
    const start = before + o.along + (o.anchor === 'START' ? 0 : o.anchor === 'END' ? free : Math.floor(free / 2));

    const strip = {
        x: monitor.x + (o.edge === 'RIGHT' ? monitor.width - thick : 0),
        y: monitor.y + (o.edge === 'BOTTOM' ? monitor.height - thick : 0),
        width: vertical ? thick : full,
        height: vertical ? full : thick,
    };
    const across = Math.max(1, thick - 2 * o.across - over);
    const bar = vertical
        ? {x: o.across, y: start, width: across, height: long}
        : {x: start, y: over + o.across, width: long, height: across};
    return {strip, bar};
}

const total = list => list.reduce((sum, item) => sum + item.size, 0);

/**
 * Puts the things on the bar one after the other.
 *
 * items: [{id, position, natural, min}] in the order the person chose, sizes along the bar.
 *   stackedTL     from the start
 *   stackedBR     from the end (the last one is the very last)
 *   centered      in the middle of what the two leave free
 *   centerMonitor in the middle of the screen; `centered` things before it go left of it, the others right
 * length: how much room there is. center: the middle of the screen on the bar's own scale.
 * Returns Map(id -> {start, size}).
 *
 * When there isn't enough room, the things with the smallest `min` compared to their natural size
 * (the taskbar) give way first; then everything does, from the last to the first.
 */
export function arrange(items, length, center = length / 2) {
    const list = items.map(i => ({...i, size: i.natural}));
    let over = total(list) - length;
    if (over > 0) {
        const soft = [...list].sort((a, b) => (b.natural - b.min) - (a.natural - a.min));
        const shrink = (item, floor) => {
            const give = Math.max(0, Math.min(over, item.size - floor));
            item.size -= give;
            over -= give;
        };
        soft.forEach(item => shrink(item, item.min));
        [...list].reverse().forEach(item => shrink(item, 0));
    }

    const out = new Map();
    const put = (group, at) => {
        for (const item of group) {
            out.set(item.id, {start: at, size: item.size});
            at += item.size;
        }
        return at;
    };

    const start = put(list.filter(i => i.position === 'stackedTL'), 0);
    const last = list.filter(i => i.position === 'stackedBR');
    const end = length - total(last);
    put(last, end);

    const middle = list.filter(i => i.position === 'centerMonitor');
    const firstMiddle = list.findIndex(i => i.position === 'centerMonitor');
    const loose = list.map((item, index) => [item, index]).filter(([i]) => i.position === 'centered');
    const between = (group, from, to) => put(group, from + Math.max(0, Math.floor((to - from - total(group)) / 2)));
    if (!middle.length) {
        between(loose.map(([i]) => i), start, end);
        return out;
    }
    const before = loose.filter(([, index]) => index < firstMiddle).map(([i]) => i);
    const after = loose.filter(([, index]) => index > firstMiddle).map(([i]) => i);
    const size = total(middle);
    const at = Math.max(start + total(before),
        Math.min(end - total(after) - size, Math.round(center - size / 2)));
    put(middle, at);
    between(before, start, at);
    between(after, at + size, end);
    return out;
}

/** Whether two rectangles come closer than `distance`. */
export function near(a, b, distance = 0) {
    return a.x < b.x + b.width + distance && b.x < a.x + a.width + distance &&
        a.y < b.y + b.height + distance && b.y < a.y + a.height + distance;
}

/** Where an actor is on the stage, in whole pixels. */
export function rectOf(actor) {
    const [x, y] = actor.get_transformed_position(), [width, height] = actor.get_transformed_size();
    return {x: Math.round(x), y: Math.round(y), width: Math.round(width), height: Math.round(height)};
}

export const contains = (r, x, y) => x >= r.x && y >= r.y && x < r.x + r.width && y < r.y + r.height;

/**
 * Where a pop-up of `width` x `height` goes: against the bar, centred on `source` (stage pixels),
 * inside `area`.
 */
export function placePopup(edge, bar, source, width, height, area, gap) {
    const clamp = (v, low, high) => Math.max(low, Math.min(high, v));
    if (isVertical(edge)) {
        return {
            x: edge === 'LEFT' ? bar.x + bar.width + gap : bar.x - gap - width,
            y: clamp(Math.round(source.y + source.height / 2 - height / 2), area.y + gap, area.y + area.height - gap - height),
        };
    }
    return {
        x: clamp(Math.round(source.x + source.width / 2 - width / 2), area.x + gap, area.x + area.width - gap - width),
        y: edge === 'TOP' ? bar.y + bar.height + gap : bar.y - gap - height,
    };
}
