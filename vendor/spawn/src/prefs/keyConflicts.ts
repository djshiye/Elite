// Finds shortcuts GNOME already uses, so the shortcut dialog can warn before one is taken over.
//
// Public API:
//   gnomeBindings(): GnomeBinding[]                      every accelerator of GNOME's keybinding schemas
//                                                        (wm, shell, mutter, media keys, custom shortcuts)
//   findConflict(accel, bindings, ignore?): GnomeBinding | null   the binding that uses `accel`, if any
//   tidyAction(summary): string                          schema summary -> the action's name
//   normaliseAccel(accel): string                        '<Primary><Super>v' and '<Super><Control>V' compare equal
//   GnomeBinding: {accel: string (normalised), action: string (what GNOME calls it)}

import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk?version=4.0';

export interface GnomeBinding {
    accel: string;
    action: string;
}

const SCHEMAS = [
    'org.gnome.desktop.wm.keybindings',
    'org.gnome.shell.keybindings',
    'org.gnome.mutter.keybindings',
    'org.gnome.mutter.wayland.keybindings',
    'org.gnome.settings-daemon.plugins.media-keys',
];
const CUSTOM_SCHEMA = 'org.gnome.settings-daemon.plugins.media-keys.custom-keybinding';

/** One spelling per combination, '' when `accel` is not an accelerator at all ('disabled', '', junk). */
export function normaliseAccel(accel: string): string {
    const [ok, keyval, mods] = Gtk.accelerator_parse(accel);
    if (!ok || keyval === 0)
        return '';
    return Gtk.accelerator_name(keyval, mods ?? 0);
}

/** The binding that already uses `accel` (compared after normalisation), skipping `ignore` (the shortcut being replaced). */
export function findConflict(accel: string, bindings: readonly GnomeBinding[], ignore = ''): GnomeBinding | null {
    const wanted = normaliseAccel(accel);
    if (wanted === '' || wanted === normaliseAccel(ignore))
        return null;
    return bindings.find(b => b.accel === wanted) ?? null;
}

/** GNOME's schema summaries read "Keybinding to toggle the notification list": keep the action itself. */
export function tidyAction(summary: string): string {
    const text = summary.trim().replace(/^(?:key ?binding|keyboard shortcut|shortcut)s? (?:to|for) /i, '');
    return text.charAt(0).toUpperCase() + text.slice(1);
}

function readSchema(source: Gio.SettingsSchemaSource, id: string, into: GnomeBinding[]): void {
    const schema = source.lookup(id, true);
    if (!schema)
        return;
    const settings = new Gio.Settings({settings_schema: schema});
    for (const key of schema.list_keys()) {
        const info = schema.get_key(key);
        if (info.get_value_type().dup_string() !== 'as')
            continue;
        const action = tidyAction(info.get_summary() ?? key);
        for (const accel of settings.get_strv(key)) {
            const accelerator = normaliseAccel(accel);
            if (accelerator !== '')
                into.push({accel: accelerator, action});
        }
    }
}

export function gnomeBindings(): GnomeBinding[] {
    const found: GnomeBinding[] = [];
    try {
        const source = Gio.SettingsSchemaSource.get_default();
        if (!source)
            return found;
        for (const id of SCHEMAS)
            readSchema(source, id, found);
        const media = source.lookup(SCHEMAS[4] as string, true);
        const custom = source.lookup(CUSTOM_SCHEMA, true);
        if (media && custom) {
            const list = new Gio.Settings({settings_schema: media}).get_strv('custom-keybindings');
            for (const path of list) {
                const item = new Gio.Settings({settings_schema: custom, path});
                const accelerator = normaliseAccel(item.get_string('binding'));
                if (accelerator !== '')
                    found.push({accel: accelerator, action: item.get_string('name') || 'a custom shortcut'});
            }
        }
    } catch {
        // an unreadable schema only means one warning less
    }
    return found;
}
