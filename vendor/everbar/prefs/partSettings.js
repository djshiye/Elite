// SPDX-License-Identifier: GPL-2.0-or-later
// The other parts of Everbar: their settings, and the switch that turns one on and off.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';

import {keptSettings} from '../shared/settings.js';

/** The part's settings, or null when its schema isn't installed. */
export function partSettings(ctx, part) {
    const id = `${ctx.metadata['settings-schema']}.${part}`;
    try {
        let source = Gio.SettingsSchemaSource.get_default();
        const own = ctx.dir.get_child('schemas');
        if (own.get_child('gschemas.compiled').query_exists(null))
            source = Gio.SettingsSchemaSource.new_from_directory(own.get_path(), source, false);
        const schema = source.lookup(id, true);
        return schema && keptSettings(id, () => new Gio.Settings({settings_schema: schema}));
    } catch (e) {
        console.warn(`Everbar: the settings of ${part} could not be read: ${e.message}`);
        return null;
    }
}

/** A switch that turns a whole part on and off. */
export function partSwitch(ctx, part) {
    const {settings} = ctx;
    const row = new Adw.SwitchRow({title: part.title, subtitle: part.subtitle});
    ctx.watch(['parts-off'], () => {
        row.active = !settings.get_strv('parts-off').includes(part.id);
    });
    row.connect('notify::active', () => {
        const off = settings.get_strv('parts-off').filter(id => id !== part.id);
        if (!row.active)
            off.push(part.id);
        if (off.sort().join() !== settings.get_strv('parts-off').sort().join())
            settings.set_strv('parts-off', off);
    });
    return row;
}
