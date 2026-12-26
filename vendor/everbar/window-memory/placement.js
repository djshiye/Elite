// SPDX-License-Identifier: GPL-2.0-or-later
// Where a window goes. No GNOME imports.
// rect: {x, y, w, h}. area: a screen's free area, {x, y, width, height}.

const NEAR = 24;       // two windows closer than this look like one
const STEP = 32;
const MAX_STEPS = 16;

const clamp = (value, min, max) => Math.max(min, Math.min(value, max));

/** `rect` moved, and made smaller if need be, so that all of it is inside `area`. */
export function fitInto(rect, area) {
    const w = clamp(Math.round(rect.w), 1, Math.max(1, area.width));
    const h = clamp(Math.round(rect.h), 1, Math.max(1, area.height));
    return {
        x: clamp(Math.round(rect.x), area.x, area.x + Math.max(0, area.width - w)),
        y: clamp(Math.round(rect.y), area.y, area.y + Math.max(0, area.height - h)),
        w, h,
    };
}

/** The screen a place is on, or null when it isn't connected. screens: [{id, connector, x, y, width, height}]. */
export function screenOf(place, screens) {
    if (place.m)
        return screens.find(s => s.id === place.m) ?? screens.find(s => s.connector === place.m) ?? null;
    if (place.mi !== undefined)
        return screens[place.mi] ?? null;
    if (place.abs) {
        return screens.find(s => place.x >= s.x && place.x < s.x + s.width &&
            place.y >= s.y && place.y < s.y + s.height) ?? null;
    }
    return null;
}

/** Steps aside, down and to the right, while another window starts at about the same point. */
export function stepAside(rect, area, others) {
    const taken = ({x, y}) => others.some(o => Math.abs(o.x - x) <= NEAR && Math.abs(o.y - y) <= NEAR);
    const roomX = area.width - rect.w;
    const roomY = area.height - rect.h;
    if (roomX < NEAR && roomY < NEAR)
        return rect;
    let next = rect;
    for (let step = 1; step <= MAX_STEPS && taken(next); step++) {
        next = {
            ...rect,
            x: area.x + (rect.x - area.x + step * STEP) % (roomX + 1),
            y: area.y + (rect.y - area.y + step * STEP) % (roomY + 1),
        };
    }
    return next;
}

/** Where to put a window that is at `current`, given its saved place. Always all of it inside `area`. */
export function targetRect(place, current, area, options, others = []) {
    const rect = {...current};
    if (options['restore-size'])
        Object.assign(rect, {w: place.w, h: place.h});
    if (options['restore-position'])
        Object.assign(rect, place.abs ? {x: place.x, y: place.y} : {x: area.x + place.x, y: area.y + place.y});
    const fitted = fitInto(rect, area);
    const spread = options['restore-position'] && options['avoid-overlap'] && !(options['restore-maximized'] && place.mx);
    return spread ? stepAside(fitted, area, others) : fitted;
}

/** `rect` in the middle of `area`, or beside the windows that are there already. */
export function centred(rect, area, others = []) {
    const {w, h} = fitInto(rect, area);
    const middle = {x: area.x + Math.round((area.width - w) / 2), y: area.y + Math.round((area.height - h) / 2), w, h};
    return stepAside(middle, area, others);
}
