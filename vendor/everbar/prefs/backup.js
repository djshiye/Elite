// SPDX-License-Identifier: GPL-2.0-or-later
// Settings in a file: what goes in, and what is accepted back. Only GLib and Gio, so the
// tests can run it without a window.
import GLib from 'gi://GLib';

import {ANCHORS, EDGES, POSITIONS, isLength, isSize} from '../shared/model.js';

const FORMAT = 'everbar-settings';
export const MAX_FILE_BYTES = 1024 * 1024;

// Written by Everbar for itself: never saved, loaded or reset.
export const INTERNAL = ['parts-waiting', 'imported', 'replaced-extensions', 'changed-start-in-overview', 'saved-states', 'request'];
// Keys holding programs that a menu would start: only loaded when the person agrees.
export const COMMAND_KEYS = [
    'context-menu-entries', 'show-apps-button-context-menu-titles', 'show-apps-button-context-menu-commands',
];

const each = (test) => v => v !== null && typeof v === 'object' && !Array.isArray(v) && Object.values(v).every(test);
const isText = v => typeof v === 'string';

const JSON_KEYS = {
    'panel-positions': each(v => EDGES.includes(v)),
    'panel-sizes': each(isSize),
    'panel-lengths': each(isLength),
    'panel-anchors': each(v => ANCHORS.includes(v)),
    'panel-element-positions': each(list => Array.isArray(list) && list.every(e =>
        isText(e?.element) && typeof e.visible === 'boolean' && POSITIONS.includes(e.position))),
    'context-menu-entries': v => Array.isArray(v) && v.every(e => isText(e?.title) && isText(e?.cmd)),
    'per-app-rules': each(each(v => typeof v === 'boolean')),
};

/** sources: {section name: Gio.Settings}. Only what the person changed goes in. */
export function makeBackup(sources) {
    const settings = {};
    for (const [section, source] of Object.entries(sources)) {
        const values = {};
        for (const key of source.settings_schema.list_keys().sort()) {
            const value = source.get_user_value(key);
            if (value !== null && !INTERNAL.includes(key))
                values[key] = value.print(true);
        }
        settings[section] = values;
    }
    return `${JSON.stringify({format: FORMAT, version: 1, settings}, null, 2)}\n`;
}

function parseValue(schema, key, text) {
    if (!isText(text))
        return null;
    try {
        const schemaKey = schema.get_key(key);
        const value = GLib.Variant.parse(schemaKey.get_value_type(), text, null, null);
        if (!schemaKey.range_check(value))
            return null;
        if (Object.hasOwn(JSON_KEYS, key) && !JSON_KEYS[key](JSON.parse(value.unpack())))
            return null;
        return value;
    } catch {
        return null;
    }
}

/**
 * Checks a file's text against the schemas of `sources`. Returns {values, skipped, commands},
 * or null if this isn't an Everbar settings file. `values` is a list of {source, key, value};
 * `commands` lists the menu programs the file would add or change.
 */
export function readBackup(text, sources) {
    let data;
    try {
        data = JSON.parse(text);
    } catch {
        return null;
    }
    if (data?.format !== FORMAT || data.version !== 1 || !data.settings || typeof data.settings !== 'object')
        return null;

    const values = [];
    let skipped = 0;
    for (const [section, entries] of Object.entries(data.settings)) {
        const source = Object.hasOwn(sources, section) ? sources[section] : null;
        for (const [key, printed] of Object.entries(entries ?? {})) {
            const known = source && !INTERNAL.includes(key) && source.settings_schema.has_key(key);
            const value = known ? parseValue(source.settings_schema, key, printed) : null;
            if (value)
                values.push({source, key, value});
            else
                skipped++;
        }
    }

    const commands = [];
    const changes = values.filter(v => COMMAND_KEYS.includes(v.key) && !v.source.get_value(v.key).equal(v.value));
    for (const {key, value} of changes) {
        if (key === 'context-menu-entries')
            commands.push(...JSON.parse(value.unpack()).map(e => `${e.title}: ${e.cmd}`));
        else if (key === 'show-apps-button-context-menu-commands')
            commands.push(...value.deepUnpack());
        else
            commands.push(...value.deepUnpack().map(title => `Show apps menu item named “${title}”`));
    }
    return {values, skipped, commands};
}

/** Back to defaults, except Everbar's own notes. */
export function resetAll(sources, keep = []) {
    for (const source of Object.values(sources)) {
        for (const key of source.settings_schema.list_keys()) {
            if (!INTERNAL.includes(key) && !keep.includes(key))
                source.reset(key);
        }
    }
}

/** Replaces the settings with the file's. Without `withCommands` the menu items stay as they are. */
export function applyBackup(sources, backup, withCommands) {
    const keep = withCommands ? [] : COMMAND_KEYS;
    resetAll(sources, keep);
    for (const {source, key, value} of backup.values) {
        if (!keep.includes(key))
            source.set_value(key, value);
    }
}
