// SPDX-License-Identifier: GPL-2.0-or-later
// Reads what a person had set in an extension that Everbar stands in for, whether or not it is still installed.
// Never writes there.
import Gio from 'gi://Gio';

import {keptSettings} from './settings.js';

/** The old settings, through Everbar's own schema for them: schemas/….old-<name>.gschema.xml. */
export function oldSettings(name) {
    const folder = Gio.File.new_for_uri(import.meta.url).get_parent().get_parent().get_child('schemas');
    const source = Gio.SettingsSchemaSource.new_from_directory(folder.get_path(), Gio.SettingsSchemaSource.get_default(), false);
    const schema = source.lookup(`org.gnome.shell.extensions.everbar.old-${name}`, false);
    if (!schema)
        throw new Error(`the schema for the old settings of ${name} is missing`);
    return keptSettings(schema.get_id(), () => new Gio.Settings({settings_schema: schema}));
}

/** A text that has to hold a JSON list or object still does. */
function reads(value, usual) {
    if (value.get_type_string() !== 's' || !/^[[{]/.test(usual.unpack()))
        return true;
    try {
        return Array.isArray(JSON.parse(value.unpack())) === usual.unpack().startsWith('[');
    } catch {
        return false;
    }
}

/**
 * Copies the keys with the same name that a person changed there, if the value fits. What they have already set
 * here stays, and everything else keeps its default.
 */
export function copyChanged(old, settings) {
    const own = settings.settings_schema;
    for (const key of old.settings_schema.list_keys()) {
        const value = old.get_user_value(key);
        if (value === null || !own.has_key(key) || !settings.is_writable(key) || settings.get_user_value(key) !== null)
            continue;
        const target = own.get_key(key);
        if (target.get_value_type().equal(value.get_type()) && target.range_check(value) && reads(value, target.get_default_value()))
            settings.set_value(key, value);
    }
}
