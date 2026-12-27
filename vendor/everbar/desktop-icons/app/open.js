// SPDX-License-Identifier: GPL-2.0-or-later
// Opening things. Files open in their default app. The only programs started from here are a launcher a person
// has allowed, a terminal and GNOME's own settings.
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';

import {reason, remember, setMode} from './files.js';

const context = () => Gdk.Display.get_default().get_app_launch_context();

const openUri = uri => new Promise((resolve, reject) => {
    Gio.AppInfo.launch_default_for_uri_async(uri, context(), null, (_o, result) => {
        try {
            Gio.AppInfo.launch_default_for_uri_finish(result);
            resolve();
        } catch (e) {
            reject(e);
        }
    });
});

/** Opens one item. Returns 'untrusted' for a launcher that may not be started. */
export async function openItem(item) {
    if (item.isLauncher && !item.isFolder) {
        if (!item.isTrusted)
            return 'untrusted';
        const app = GioUnix.DesktopAppInfo.new_from_filename(item.file.get_path());
        if (!app)
            throw new Error('This launcher is broken, or the program it starts isn’t installed.');
        app.launch([], context());
        return '';
    }
    await openUri(item.file.get_uri());
    return '';
}

export const openFolder = folder => openUri(folder.get_uri());

/** “Allow Launching”: executable and trusted. */
export async function allowLaunching(item) {
    await setMode(item.file, item.mode | 0o100);
    await remember(item.file, {trusted: 'true'});
}

export function openWith(app, files) {
    app.launch(files, context());
}

export function showProperties(files, failed) {
    Gio.DBus.session.call('org.freedesktop.FileManager1', '/org/freedesktop/FileManager1', 'org.freedesktop.FileManager1',
        'ShowItemProperties', new GLib.Variant('(ass)', [files.map(f => f.get_uri()), '']), null,
        Gio.DBusCallFlags.NONE, -1, null, (bus, result) => {
            try {
                bus.call_finish(result);
            } catch (e) {
                failed(`Couldn’t show the properties: ${reason(e)}`);
            }
        });
}

const TERMINALS = [
    ['xdg-terminal-exec'], ['ptyxis', '--new-window'], ['kgx'], ['gnome-terminal'], ['konsole'], ['xfce4-terminal'],
    ['kitty'], ['alacritty'], ['foot'],
];

/** The command for a terminal in `folder`, or null. */
export function terminal(folder) {
    const found = TERMINALS.find(([name]) => GLib.find_program_in_path(name));
    if (!found)
        return null;
    // Ptyxis runs once for all its windows, so the folder has to be said.
    return found[0] === 'ptyxis' ? [...found, '-d', folder.get_path()] : found;
}

export function openTerminal(folder) {
    const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.NONE});
    launcher.set_cwd(folder.get_path());
    launcher.spawnv(terminal(folder));
}

export function openSettingsPanel(id) {
    const app = GioUnix.DesktopAppInfo.new(id);
    if (!app)
        throw new Error('Settings isn’t installed.');
    app.launch([], context());
}

export function openPreferences(uuid, failed) {
    Gio.DBus.session.call('org.gnome.Shell.Extensions', '/org/gnome/Shell/Extensions', 'org.gnome.Shell.Extensions',
        'OpenExtensionPrefs', new GLib.Variant('(ssa{sv})', [uuid, '', {}]), null,
        Gio.DBusCallFlags.NONE, -1, null, (bus, result) => {
            try {
                bus.call_finish(result);
            } catch (e) {
                failed(`Couldn’t open the settings: ${reason(e)}`);
            }
        });
}
