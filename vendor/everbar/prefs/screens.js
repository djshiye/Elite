// SPDX-License-Identifier: GPL-2.0-or-later
// The screens that are connected, asked from GNOME (Mutter).
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {screenList} from '../shared/model.js';

/** Resolves to the screens (see screenList), or to [] when GNOME can't say. */
export function readScreens() {
    return new Promise(resolve => {
        Gio.DBus.session.call(
            'org.gnome.Mutter.DisplayConfig', '/org/gnome/Mutter/DisplayConfig',
            'org.gnome.Mutter.DisplayConfig', 'GetCurrentState', null, null,
            Gio.DBusCallFlags.NONE, 5000, null, (bus, result) => {
                try {
                    const [, monitors, logical] = bus.call_finish(result).recursiveUnpack();
                    const products = new Map(monitors.map(([spec, , props]) =>
                        [spec[0], props['display-name'] || spec[2]]));
                    resolve(screenList(logical.map(([, , , , primary, specs]) => {
                        const [connector, vendor, product, serial] = specs[0];
                        return {connector, vendor, serial, product: products.get(connector) || product, primary};
                    })));
                } catch (e) {
                    console.warn(`Everbar: the screens could not be read: ${e instanceof GLib.Error ? e.message : e}`);
                    resolve([]);
                }
            });
    });
}

/** A short name a person can tell screens apart by: the model, or the socket when two are alike. */
export function screenName(screen, screens) {
    const plain = s => s.product || s.connector || 'Screen';
    const twice = screens.filter(s => plain(s) === plain(screen)).length > 1;
    const name = twice && screen.connector ? screen.connector : plain(screen);
    return `${screen.index + 1}. ${name}${screen.primary ? ' (main)' : ''}`;
}
