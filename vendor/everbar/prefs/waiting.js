// SPDX-License-Identifier: GPL-2.0-or-later
// Says so when a part of Everbar is waiting because an extension doing the same job is on.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {CONFLICTS} from '../shared/conflicts.js';
import {waitingFor} from '../shared/model.js';
import {actionRow, label} from './rows.js';

export const PARTS = [
    {id: 'bar', title: 'Bar', subtitle: 'The bar itself, your apps and window previews', it: 'Everbar’s bar'},
    {id: 'desktop-tweaks', title: 'Desktop tweaks', subtitle: 'Show, hide and move parts of GNOME', it: 'Everbar’s desktop tweaks'},
    {id: 'window-memory', title: 'Window memory', subtitle: 'Windows open where you left them', it: 'Everbar’s window memory'},
    {id: 'extension-menu', title: 'Extension menu', subtitle: 'Turn extensions on and off from the bar', it: 'Everbar’s extension menu'},
    {id: 'keep-awake', title: 'Keep awake', subtitle: 'A switch in Quick Settings that keeps the screen on', it: '“Keep awake”'},
    {id: 'window-snap', title: 'Window snapping', subtitle: 'Drag a window to a corner, or into a zone', it: '“Window snapping”'},
    {id: 'system-monitor', title: 'System monitor', subtitle: 'How busy and how warm your computer is, on the bar', it: '“System monitor”'},
    {id: 'desktop-icons', title: 'Desktop icons', subtitle: 'The files in your Desktop folder', it: '“Desktop icons”'},
];

function turnOff(ctx, uuid, name, button) {
    button.sensitive = false;
    Gio.DBus.session.call(
        'org.gnome.Shell.Extensions', '/org/gnome/Shell/Extensions', 'org.gnome.Shell.Extensions',
        'DisableExtension', new GLib.Variant('(s)', [uuid]), null,
        Gio.DBusCallFlags.NONE, 10000, null, (bus, result) => {
            button.sensitive = true;
            let done = false;
            try {
                [done] = bus.call_finish(result).deepUnpack();
            } catch (e) {
                console.warn(`Everbar: ${uuid} could not be turned off: ${e.message}`);
            }
            if (!done)
                ctx.window.add_toast(new Adw.Toast({title: `Couldn’t turn ${name} off. Try the Extensions app.`}));
        });
}

/** A group with one warning row per waiting part among `parts`; hidden when none waits. */
export function waitingGroup(ctx, parts = PARTS.map(p => p.id)) {
    const group = new Adw.PreferencesGroup();
    let rows = [];
    ctx.watch(['parts-waiting'], () => {
        rows.forEach(row => group.remove(row));
        rows = [];
        const waiting = ctx.settings.get_strv('parts-waiting');
        for (const part of PARTS.filter(p => parts.includes(p.id))) {
            const uuid = waitingFor(waiting, part.id);
            if (!uuid)
                continue;
            const name = CONFLICTS[part.id]?.[uuid] ?? uuid;
            const row = actionRow(`${name} is on, so ${part.it} is waiting`, `Turn ${name} off to use it.`);
            row.title_lines = 0;
            row.add_prefix(new Gtk.Image({icon_name: 'dialog-warning-symbolic', css_classes: ['warning']}));
            const button = new Gtk.Button({
                label: 'Turn it off', valign: Gtk.Align.CENTER, css_classes: ['suggested-action'],
            });
            label(button, `Turn off ${name}`);
            button.connect('clicked', () => turnOff(ctx, uuid, name, button));
            row.add_suffix(button);
            group.add(row);
            rows.push(row);
        }
        group.visible = rows.length > 0;
    });
    return group;
}
