// Settings window: after a package update the window is the NEW version while the shell still runs the old code.
// Ask the running extension which version it runs (the read-only RunningVersion property on its session-bus
// name: nothing a user setting or another program can write) and, when it differs from this window's own version,
// show a banner across the top of the window (every page) with a Log Out… button: "Spawn was updated to 1.2.0. Log out and
// back in to finish the update." No answer (the extension is off, or not running) shows nothing.
//
// Public API:
//   showUpdateNoticeIfNeeded(window, installedVersion: string | null): void   fire and forget; never throws
//   showBanner(window, message, button?): Adw.Banner | null     shared with prefs/statusBanner.ts
//   logOut(): void                                              GNOME's own log-out confirmation

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import type Gtk from 'gi://Gtk?version=4.0';
import GLib from 'gi://GLib';

import {DBUS_NAME, DBUS_PATH} from '../core/constants.js';
import {RUNNING_VERSION_PROPERTY, updateMessage, updatePending} from '../core/updateNotice.js';

export interface BannerButton {
    label: string;
    onClick(banner: Adw.Banner): void;
}

/** A banner across the top of the window, under the header bar, over every page; a toast if the window has no toolbar view. */
export function showBanner(window: Adw.PreferencesWindow, message: string, button?: BannerButton): Adw.Banner | null {
    const bar = findToolbarView(window.get_content());
    if (!bar) {
        window.add_toast(new Adw.Toast({title: message, timeout: 0}));
        return null;
    }
    const banner = new Adw.Banner({title: message, button_label: button?.label ?? 'Dismiss', revealed: true});
    banner.connect('button-clicked', () => {
        if (button)
            button.onClick(banner);
        else
            banner.revealed = false;
    });
    bar.add_top_bar(banner);
    return banner;
}

/** Asks GNOME to log out; the session manager shows its own confirmation dialog (mode 0 = normal). */
export function logOut(): void {
    try {
        Gio.DBus.session.call(
            'org.gnome.SessionManager', '/org/gnome/SessionManager', 'org.gnome.SessionManager', 'Logout',
            new GLib.Variant('(u)', [0]), null, Gio.DBusCallFlags.NONE, -1, null, null,
        );
    } catch {
        // no session manager on the bus: nothing to do
    }
}

function findToolbarView(widget: Gtk.Widget | null): Adw.ToolbarView | null {
    for (let w = widget; w; w = w.get_next_sibling()) {
        if (w instanceof Adw.ToolbarView)
            return w;
        const inner = findToolbarView(w.get_first_child());
        if (inner)
            return inner;
    }
    return null;
}

export function showUpdateNoticeIfNeeded(window: Adw.PreferencesWindow, installedVersion: string | null): void {
    try {
        Gio.DBus.session.call(
            DBUS_NAME, DBUS_PATH, 'org.freedesktop.DBus.Properties', 'Get',
            new GLib.Variant('(ss)', [DBUS_NAME, RUNNING_VERSION_PROPERTY]),
            new GLib.VariantType('(v)'), Gio.DBusCallFlags.NONE, 2000, null,
            (connection: Gio.DBusConnection | null, result: Gio.AsyncResult) => {
                try {
                    const reply = connection?.call_finish(result);
                    const running = (reply?.deepUnpack() as [unknown] | undefined)?.[0];
                    const version = running instanceof GLib.Variant ? running.get_string()[0] : null;
                    if (installedVersion && updatePending(version, installedVersion))
                        showBanner(window, updateMessage(installedVersion), {label: 'Log Out…', onClick: logOut});
                } catch {
                    // the extension is not running: nothing to say
                }
            },
        );
    } catch {
        // no session bus: nothing to say
    }
}
