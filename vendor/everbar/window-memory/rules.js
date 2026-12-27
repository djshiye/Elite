// SPDX-License-Identifier: GPL-2.0-or-later
// What window memory writes down, and what applies to which app. No GNOME imports.
//
// saved-states: {name: [place, …]}, one place for each window that was open at once, the name used last at the end.
//   place: {x, y, w, h: inside the screen's free area, m: screen, mx: maximised, ws: workspace, mn: minimised,
//           ab: always on top, st: on all workspaces, a: the set of screens it was made with, o: its places with
//           other sets of screens}. Places from Deja Window may have abs: 1 (x and y are on the whole desktop) and mi
//           (the screen's number) in place of m, and don't have a.
// per-app-rules: {name: {setting: true or false}}, where 'enabled' says if its windows take part at all.
//
// A name is what an app gives its windows (WM_CLASS), or one of these, which a person makes:
//   app-pattern:…     apps whose name fits a regular expression
//   title:…           windows with exactly this title
//   title-pattern:…   windows whose title fits a regular expression
// So the only titles in here are the ones in a person's own rules. A window's title is compared and then forgotten.

import {screenOf} from './placement.js';

export const MAX_APPS = 100;
export const MAX_WINDOWS = 4;
const MAX_OTHERS = 3;           // sets of screens a window has places for, next to the one used last
export const MAX_TEXT = 200;    // of a rule's title or pattern

/** The settings a rule can answer for one app. */
export const OPTIONS = Object.freeze([
    'restore-size', 'restore-position', 'restore-maximized', 'restore-workspace', 'switch-to-workspace',
    'restore-minimized', 'restore-above', 'restore-sticky', 'avoid-overlap', 'center-new', 'locked',
]);

const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const isCount = value => Number.isInteger(value) && value >= 0;

const KINDS = [
    {start: 'app-pattern:', by: 'app', isPattern: true},
    {start: 'title-pattern:', by: 'title', isPattern: true},
    {start: 'title:', by: 'title', isPattern: false},
];

export const cleanName = value => typeof value === 'string' ? value.trim() : '';

/** What a name stands for: {by: 'app' or 'title', isPattern, text}. */
export function readName(name) {
    const kind = KINDS.find(k => name.startsWith(k.start));
    return kind ? {by: kind.by, isPattern: kind.isPattern, text: name.slice(kind.start.length)}
        : {by: 'app', isPattern: false, text: name};
}

export function makeName({by, isPattern, text}) {
    const kind = KINDS.find(k => k.by === by && k.isPattern === isPattern);
    return `${kind?.start ?? ''}${text.trim()}`;
}

/** Whether a person made this name, so that it stays until they remove it. */
export const isOwnRule = name => KINDS.some(k => name.startsWith(k.start));

/** Only what belongs in a place, or null if it isn't one. */
export function cleanPlace(raw, isOther = false) {
    if (!isObject(raw) || ![raw.x, raw.y, raw.w, raw.h].every(Number.isFinite) || raw.w <= 0 || raw.h <= 0)
        return null;
    const place = {x: Math.round(raw.x), y: Math.round(raw.y), w: Math.round(raw.w), h: Math.round(raw.h)};
    if (typeof raw.m === 'string' && raw.m.trim())
        place.m = raw.m.trim();
    else if (isCount(raw.mi))
        place.mi = raw.mi;
    if (isCount(raw.ws))
        place.ws = raw.ws;
    for (const flag of ['abs', 'mx', 'mn', 'ab', 'st']) {
        if (raw[flag] === 1 || raw[flag] === true)
            place[flag] = 1;
    }
    if (typeof raw.a === 'string' && raw.a)
        place.a = raw.a;
    const others = isOther || !Array.isArray(raw.o) ? []
        : raw.o.map(other => cleanPlace(other, true)).filter(Boolean).slice(0, MAX_OTHERS);
    if (others.length)
        place.o = others;
    return place;
}

function parse(text) {
    try {
        const value = JSON.parse(text);
        return isObject(value) ? Object.entries(value) : [];
    } catch {
        return [];
    }
}

/** The saved places as a Map(name → [place]). Anything that isn't one is left out. */
export function parsePlaces(text) {
    const places = new Map();
    for (const [key, value] of parse(text)) {
        const name = cleanName(key);
        const list = (Array.isArray(value) ? value : [value]).slice(0, MAX_WINDOWS).map(raw => cleanPlace(raw)).filter(Boolean);
        if (name && readName(name).text && list.length)
            places.set(name, list);
    }
    return places;
}

export const placesText = places => JSON.stringify(Object.fromEntries(places));

/** A short name for the set of screens that is connected, whatever their order. */
export function setOfScreens(screens) {
    let hash = 5381;
    for (const char of screens.map(s => s.id).sort().join('\n'))
        hash = (hash * 33 ^ char.codePointAt(0)) >>> 0;
    return hash.toString(36);
}

/** Writes one place into `places`; the name that was used longest ago makes room when there are too many. */
export function keepPlace(places, name, slot, place) {
    if (slot >= MAX_WINDOWS)
        return;
    const list = [...places.get(name) ?? []];
    const index = Math.min(slot, list.length);
    const {o: others = [], ...before} = list[index] ?? {};
    const {o: _o, ...now} = place;
    const kept = now.a ? [before, ...others].filter(other => other.a && other.a !== now.a || others.includes(other) && !other.a)
        .slice(0, MAX_OTHERS) : [];
    list[index] = kept.length ? {...now, o: kept} : now;
    places.delete(name);
    places.set(name, list);
    for (const oldest of places.keys()) {
        if (places.size <= MAX_APPS)
            break;
        places.delete(oldest);
    }
}

/**
 * The place for a name's window number `slot`, as it was with these `screens`, or else as it was last.
 * A window without one of its own starts from the first one's, unless `isStrict`.
 */
export function placeFor(places, name, slot, screens = [], isStrict = false) {
    const list = places.get(name) ?? [];
    const latest = list[slot] ?? (isStrict ? null : list[0]);
    if (!latest)
        return null;
    const {o: others = [], ...last} = latest;
    const all = [last, ...others];
    const set = setOfScreens(screens);
    return all.find(place => place.a === set) ?? all.find(place => screenOf(place, screens)) ?? last;
}

export function cleanRule(raw) {
    const rule = {};
    for (const key of ['enabled', ...OPTIONS]) {
        if (typeof raw?.[key] === 'boolean')
            rule[key] = raw[key];
    }
    return rule;
}

export function parseRules(text) {
    const rules = new Map();
    for (const [key, value] of parse(text)) {
        const name = cleanName(key);
        const rule = cleanRule(value);
        if (name && readName(name).text && (isOwnRule(name) || Object.keys(rule).length))
            rules.set(name, rule);
    }
    return rules;
}

export const rulesText = rules => JSON.stringify(Object.fromEntries(rules));

/**
 * The name of the rule for a window, or null. A title says more than an app, and a whole name more than a pattern;
 * of two patterns the first one counts. fits(pattern, text) answers for a regular expression.
 */
export function ruleFor(rules, {app, title}, fits) {
    const byPattern = (kind, text) => text ? [...rules.keys()].find(name => {
        const {by, isPattern, text: pattern} = readName(name);
        return isPattern && by === kind && fits(pattern, text);
    }) : null;
    const exact = makeName({by: 'title', isPattern: false, text: title});
    if (title.trim() && rules.has(exact))
        return exact;
    return byPattern('title', title) ?? (rules.has(app) ? app : byPattern('app', app)) ?? null;
}

/** The name a window's places go by: the rule's if that goes by title, or else the app's. */
export const placeName = (rule, app) => rule && readName(rule).by === 'title' ? rule : app;

/** The options for windows with this rule (null: no rule), or null when they are left alone. */
export function optionsFor(options, rules, name, isOnlyRules = false) {
    const rule = rules.get(name);
    if (rule ? rule.enabled === false : isOnlyRules)
        return null;
    return {...options, ...rule};
}

/** Gives a rule another name; its places go with it. False when that name has a rule already. */
export function renameRule(rules, places, from, to) {
    if (from === to)
        return true;
    if (rules.has(to))
        return false;
    // In the same position, because of two patterns the first one counts.
    const all = [...rules].map(([name, rule]) => [name === from ? to : name, rule]);
    rules.clear();
    all.forEach(([name, rule]) => rules.set(name, rule));
    if (places.has(from) && readName(to).by === 'title')
        places.set(to, places.get(from));
    if (isOwnRule(from))
        places.delete(from);
    return true;
}
