// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME Shell can stop responding for good when the clean-up of unused memory drops a Gio.Settings at the moment
// a setting changes. So there is one for each schema, and it stays for as long as the program runs. There are few.
import Gio from 'gi://Gio';

const kept = new Map();

/** The settings for a schema: made by `make` the first time, the same ones after that. */
export function keptSettings(id, make) {
    if (!kept.has(id))
        kept.set(id, make());
    return kept.get(id);
}

/** GNOME's own settings, or null where GNOME doesn't have them. */
export function gnomeSettings(id) {
    const schema = Gio.SettingsSchemaSource.get_default().lookup(id, true);
    return schema && keptSettings(id, () => new Gio.Settings({settings_schema: schema}));
}
