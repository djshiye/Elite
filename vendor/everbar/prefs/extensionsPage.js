// SPDX-License-Identifier: GPL-2.0-or-later
// The extension menu's settings: its buttons, its keys, and which extensions it lists.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {APPS, WEBSITE, toggled} from '../extension-menu/list.js';
import {actionRow, comboRow, group, page, resetButton, sensitiveWhen, subpage, switchRow} from './rows.js';

const KEYS = [
    ['Search', 'Type'],
    ['Switch the extension on or off', 'Enter or Space'],
    ['Press the button beside it', 'Left Ctrl or right-click'],
    ['Press a button at the bottom', 'Alt and 1 to 5'],
    ['Show hidden extensions', 'Right Shift'],
    ['Choose what is listed', 'Right Ctrl'],
];

/** The apps to pick from: known ones for extensions first. */
function appChoices(current) {
    const apps = Gio.AppInfo.get_all().filter(app => app.should_show() || APPS.includes(app.get_id()));
    const named = app => [app.get_id(), app.get_display_name()];
    const known = APPS.map(id => apps.find(app => app.get_id() === id)).filter(app => app);
    const others = apps.filter(app => app.get_id() && !known.includes(app))
        .sort((a, b) => a.get_display_name().localeCompare(b.get_display_name()));
    const choices = [['', 'The one you have'], [WEBSITE, 'extensions.gnome.org'], ...known.map(named), ...others.map(named)];
    if (!choices.some(([id]) => id === current))
        choices.push([current, `${current} (not installed)`]);
    return choices;
}

/** The installed extensions, as [uuid, name], from GNOME. */
function readExtensions(done) {
    Gio.DBus.session.call('org.gnome.Shell.Extensions', '/org/gnome/Shell/Extensions', 'org.gnome.Shell.Extensions',
        'ListExtensions', null, null, Gio.DBusCallFlags.NONE, 10000, null, (bus, result) => {
            try {
                const [all] = bus.call_finish(result).recursiveUnpack();
                done(Object.entries(all).map(([uuid, {name}]) => [uuid, name || uuid])
                    .sort((a, b) => a[1].localeCompare(b[1])));
            } catch (e) {
                console.warn(`Everbar: GNOME did not say which extensions there are: ${e.message}`);
                done([]);
            }
        });
}

function listGroup(ctx, result) {
    const {settings} = ctx;
    const key = 'ignore-list';
    const list = group(result, 'Extensions in the menu', 'Switch off the ones you don’t need to see. They keep working.');
    const reset = resetButton('Extensions in the menu', () => settings.reset(key));
    list.header_suffix = reset;
    ctx.watch([key], () => {
        reset.visible = settings.get_user_value(key) !== null;
    });
    readExtensions(extensions => {
        for (const [uuid, title] of extensions) {
            const row = new Adw.SwitchRow({title, use_markup: false});
            ctx.watch([key], () => {
                row.active = !settings.get_strv(key).includes(uuid);
            });
            row.connect('notify::active', () => {
                const hidden = settings.get_strv(key);
                if (row.active === hidden.includes(uuid))
                    settings.set_strv(key, toggled(hidden, uuid));
            });
            list.add(row);
        }
        list.visible = extensions.length > 0;
    });
}

export function extensionsPage(ctx) {
    const {settings} = ctx;
    const result = page('What is in the menu', 'application-x-addon-symbolic', 'extensions');

    const beside = group(result, 'Beside each extension');
    beside.add(comboRow(ctx, 'button-icon', 'Button', [[0, 'Settings'], [1, 'Remove'], [2, 'Website']]));

    const buttons = group(result, 'Buttons at the bottom');
    buttons.add(switchRow(ctx, 'extension-button', 'Extensions app', 'Opens the app for all your extensions'));
    const app = comboRow(ctx, 'extension-appid', 'App to open', appChoices(settings.get_string('extension-appid')));
    app.expression = Gtk.PropertyExpression.new(Gtk.StringObject.$gtype, null, 'string');
    app.enable_search = true;
    buttons.add(sensitiveWhen(ctx, app, ['extension-button'], s => s.get_boolean('extension-button')));
    buttons.add(switchRow(ctx, 'filter-button', 'Show hidden', 'Lists the hidden extensions too, until the menu closes'));
    buttons.add(switchRow(ctx, 'remove-button', 'Remove', 'Turns the button beside each extension into a bin'));
    buttons.add(switchRow(ctx, 'homepage-button', 'Websites', 'Turns it into a link to the extension’s website'));
    buttons.add(switchRow(ctx, 'ignore-button', 'Choose what is listed'));
    buttons.add(switchRow(ctx, 'enable-tooltip', 'Names when you point at them'));

    listGroup(ctx, result);

    const keys = group(result, 'Keys', 'While the menu is open.');
    for (const [title, text] of KEYS) {
        const row = actionRow(title);
        row.add_suffix(new Gtk.Label({label: text, css_classes: ['dim-label']}));
        keys.add(row);
    }
    return subpage('What is in the menu', result);
}
