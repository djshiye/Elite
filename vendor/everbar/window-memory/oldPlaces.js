// SPDX-License-Identifier: GPL-2.0-or-later
// Deja Window's settings, which are JSON in text, as window memory's own. No GNOME imports.
// The titles that come over are the ones in a person's own rules. It also kept a list of every title it saw, which stays behind.
import {cleanName, cleanPlace, isOwnRule, makeName, placesText, readName, rulesText} from './rules.js';

const NAMES = {
    'restore_size': 'restore-size',
    'restore_pos': 'restore-position',
    'restore_maximized': 'restore-maximized',
    'restore_workspace': 'restore-workspace',
    'switch_to_workspace': 'switch-to-workspace',
    'restore_minimized': 'restore-minimized',
    'restore_above': 'restore-above',
    'restore_sticky': 'restore-sticky',
    'avoid_overlap': 'avoid-overlap',
    'locked': 'locked',
};

function parse(text) {
    try {
        return JSON.parse(text) ?? {};
    } catch {
        return {};
    }
}

const listOf = value => Array.isArray(value) ? value : [];

/** The options in one of its objects, under our names. */
function optionsIn(object) {
    return Object.fromEntries(Object.entries(NAMES)
        .filter(([old]) => typeof object[old] === 'boolean').map(([old, key]) => [key, object[old]]));
}

/** Our name for what an entry is about: a name, or {wm_class, match_mode, is_regex}. */
function nameOf(entry) {
    const text = cleanName(typeof entry === 'string' ? entry : entry?.wm_class);
    return text && makeName({by: entry?.match_mode === 'title' ? 'title' : 'app', isPattern: entry?.is_regex === true, text});
}

/** All of a rule: what it doesn't name is off, whatever goes for other apps. */
function ruleIn(entry) {
    const rule = {};
    for (const [old, key] of Object.entries(NAMES)) {
        const value = entry[old] ?? old === 'avoid_overlap';
        if (key !== 'locked' || value === true)
            rule[key] = value === true;
    }
    return entry.enabled === false ? {...rule, enabled: false} : rule;
}

// 'maker|model|serial number', or 'plug|maker|model' for a screen without a number; mirrored ones have a + between them.
function screenName(text) {
    const parts = typeof text === 'string' ? text.split('+')[0].split('|') : [];
    if (parts.length < 2 || /^[A-Za-z-]+-\d+(-\d+)*$/.test(parts[0]))
        return parts[0];
    return parts.length === 3 ? `${parts[0]}-${parts[2]}` : parts[0];
}

const statesIn = state => ({
    mx: state.maximized, ws: state.workspace, mn: state.minimized, ab: state.above, st: state.sticky,
});

/** What it saved for one name: a place for each set of screens, or in older versions a single one. */
function placeOf(state) {
    const places = Object.values(state?.layouts ?? {}).map(one => one && cleanPlace({
        x: one.rx ?? 0, y: one.ry ?? 0, w: one.width, h: one.height, m: screenName(one.monitorId), ...statesIn(one),
    })).filter(Boolean);
    if (places.length)
        return cleanPlace({...places.at(-1), o: places.slice(0, -1).reverse()});
    const screen = state?.monitor ?? state?.monitor_index;
    return state && cleanPlace({
        x: state.x ?? 0, y: state.y ?? 0, w: state.w ?? state.width, h: state.h ?? state.height,
        abs: 1, m: screen, mi: screen, ...statesIn(state),
    });
}

/** The three texts as {options, rules, places, isOnlyRules, isOn}; rules and places are texts, or null when there are none. */
export function convert({defaults, apps, states}) {
    const general = parse(defaults);
    const rules = new Map();
    for (const entry of listOf(parse(apps))) {
        const name = nameOf(entry);
        // A rule that was off counted as none, and then the general settings went for that app, if they were on.
        if (name && !rules.has(name) && !(entry.enabled === false && general.enabled === true))
            rules.set(name, ruleIn(entry));
    }
    const isOnlyRules = rules.size > 0 && general.enabled !== true;
    for (const entry of [...listOf(general.excluded_wm_classes), ...listOf(general.excluded_apps)]) {
        const name = nameOf(entry);
        if (name && !rules.has(name))
            rules.set(name, {enabled: false});
    }
    const places = new Map();
    for (const [text, state] of Object.entries(parse(states))) {
        const place = placeOf(state);
        // It wrote the places of a rule down under the rule's text.
        const own = [...rules.keys()].find(name => isOwnRule(name) && readName(name).text === text.replace(/^title:/, ''));
        const name = own ?? cleanName(text);
        // A pattern for apps has no place of its own here, and a title without a rule doesn't come over.
        if (place && name && (own ? readName(own).by === 'title' : !isOwnRule(name)))
            places.set(name, [place]);
    }
    return {
        options: optionsIn(general),
        rules: rules.size ? rulesText(rules) : null,
        places: places.size ? placesText(places) : null,
        isOnlyRules,
        isOn: isOnlyRules || general.enabled !== false,
    };
}
