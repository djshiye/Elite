// SPDX-License-Identifier: GPL-2.0-or-later
// What the settings window knows about the stored values: the list of things on the bar, how a
// screen is named, and how the per-screen JSON keys are read and written. No GNOME imports, so
// the tests run it on its own.

export const EDGES = ['TOP', 'BOTTOM', 'LEFT', 'RIGHT'];
export const ANCHORS = ['START', 'MIDDLE', 'END'];
export const POSITIONS = ['stackedTL', 'stackedBR', 'centered', 'centerMonitor'];

export const DEFAULT_ELEMENTS = Object.freeze([
    ['showAppsButton', true, 'stackedTL'],
    ['activitiesButton', false, 'stackedTL'],
    ['leftBox', true, 'stackedTL'],
    ['taskbar', true, 'stackedTL'],
    ['centerBox', true, 'stackedBR'],
    ['rightBox', true, 'stackedBR'],
    ['dateMenu', true, 'stackedBR'],
    ['systemMenu', true, 'stackedBR'],
    ['desktopButton', true, 'stackedBR'],
].map(([element, visible, position]) => Object.freeze({element, visible, position})));

export const defaultElements = () => DEFAULT_ELEMENTS.map(e => ({...e}));

/**
 * A clean copy of a stored element list: known elements once each, with a valid position.
 * Elements the list leaves out are added at the end, as they are by default.
 */
export function cleanElements(list) {
    const out = [];
    const seen = new Set();
    for (const item of Array.isArray(list) ? list : []) {
        const def = DEFAULT_ELEMENTS.find(d => d.element === item?.element);
        if (!def || seen.has(def.element))
            continue;
        seen.add(def.element);
        out.push({
            element: def.element,
            visible: typeof item.visible === 'boolean' ? item.visible : def.visible,
            position: POSITIONS.includes(item.position) ? item.position : def.position,
        });
    }
    for (const def of DEFAULT_ELEMENTS) {
        if (!seen.has(def.element))
            out.push({...def});
    }
    return out;
}

/** A copy of `list` with the item at `from` moved to `to`. */
export function moved(list, from, to) {
    const out = [...list];
    if (from < 0 || from >= out.length || to < 0 || to >= out.length || from === to)
        return out;
    out.splice(to, 0, ...out.splice(from, 1));
    return out;
}

export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- screens --------------------------------------------------------------

/**
 * monitors: [{connector, vendor, serial, product, primary}] in GNOME's order.
 * Returns them with `id` and `index`.
 */
export function screenList(monitors) {
    const used = new Set();
    return monitors.map((m, index) => {
        let id = m.vendor && m.serial ? `${m.vendor}-${m.serial}` : m.connector || String(index);
        if (used.has(id))
            id = m.connector && !used.has(m.connector) ? m.connector : String(index);
        used.add(id);
        return {...m, id, index};
    });
}

/** The screen with the main bar: the one `key` (id or index) names, or GNOME's main screen. */
export function primaryScreen(screens, key) {
    return screens.find(s => s.id === key) ??
        (/^\d+$/.test(key) ? screens[Number(key)] : undefined) ??
        screens.find(s => s.primary) ??
        screens[0];
}

// ---- per-screen JSON ------------------------------------------------------

export function parseObject(text) {
    try {
        const value = JSON.parse(text);
        return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
    } catch {
        return {};
    }
}

export const isEdge = v => EDGES.includes(v);
export const isAnchor = v => ANCHORS.includes(v);
export const isSize = v => Number.isInteger(v) && v >= 16 && v <= 128;
export const isLength = v => Number.isInteger(v) && (v === -1 || v >= 20 && v <= 100);
export const isElements = v => Array.isArray(v);

/**
 * The value for `screen`, by its id or its index. With no screen (the screens are unknown),
 * the first stored value. `fallback` when there is none.
 */
export function readScreen(text, screen, fallback, valid) {
    const all = parseObject(text);
    const candidates = screen
        ? [all[screen.id], all[String(screen.index)]]
        : Object.values(all);
    return candidates.find(v => v !== undefined && valid(v)) ?? fallback;
}

/**
 * The new JSON after writing `value`. `screen` null means every screen. When the screens are
 * unknown, every stored entry and the first four indexes get the value, which every reader finds.
 */
export function writeScreen(text, screens, screen, value) {
    const all = parseObject(text);
    if (screen) {
        delete all[String(screen.index)];
        all[screen.id] = value;
    } else if (screens.length) {
        for (const key of Object.keys(all)) {
            if (/^\d{1,2}$/.test(key))
                delete all[key];
        }
        for (const s of screens)
            all[s.id] = value;
    } else {
        for (const key of new Set([...Object.keys(all), '0', '1', '2', '3']))
            all[key] = value;
    }
    return JSON.stringify(all);
}

// ---- menu items -----------------------------------------------------------

/** The bar menu's own items: [{title, cmd}]. Anything else in the text is dropped. */
export function parseMenuEntries(text) {
    try {
        const list = JSON.parse(text);
        return Array.isArray(list)
            ? list.filter(e => typeof e?.title === 'string' && typeof e?.cmd === 'string')
                .map(e => ({title: e.title, cmd: e.cmd}))
            : [];
    } catch {
        return [];
    }
}

// ---- parts ----------------------------------------------------------------

/** The extension `part` waits for, from the strings "part=uuid", or ''. */
export function waitingFor(waiting, part) {
    const entry = waiting.find(w => w.startsWith(`${part}=`));
    return entry ? entry.slice(part.length + 1) : '';
}
