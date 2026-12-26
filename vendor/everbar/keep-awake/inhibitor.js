// SPDX-License-Identifier: GPL-2.0-or-later
// Asks GNOME's session manager not to blank the screen or sleep. It lets go by itself if GNOME Shell is gone.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const NAME = 'org.gnome.SessionManager';

const call = (method, args, reply) => new Promise((resolve, reject) => {
    Gio.DBus.session.call(NAME, '/org/gnome/SessionManager', NAME, method, args, reply && new GLib.VariantType(reply),
        Gio.DBusCallFlags.NO_AUTO_START, 10000, null, (bus, result) => {
            try {
                resolve(bus.call_finish(result).deepUnpack());
            } catch (e) {
                reject(e);
            }
        });
});

export class Inhibitor {
    constructor(app, reason) {
        this._app = app;
        this._reason = reason;
        this._wanted = 0;
        this._held = 0;
        this._cookie = 0;
        this._isWorking = false;
    }

    /** `flags`: what not to do; 0 to let go. Resolves when GNOME has it, and to false if it refused. */
    async set(flags) {
        this._wanted = flags;
        if (this._isWorking)
            return true;
        this._isWorking = true;
        try {
            // It can be changed again before GNOME has answered.
            while (this._held !== this._wanted) {
                const wanted = this._wanted;
                const old = this._cookie;
                // The new one first, so there is no moment without.
                const cookie = wanted ? (await call('Inhibit', new GLib.Variant('(susu)', [this._app, 0, this._reason, wanted]), '(u)'))[0] : 0;
                this._cookie = cookie;
                this._held = wanted;
                if (old)
                    await call('Uninhibit', new GLib.Variant('(u)', [old]), null);
            }
            return true;
        } catch (e) {
            console.warn(`Everbar: GNOME could not be asked to stay awake: ${e.message}`);
            return false;
        } finally {
            this._isWorking = false;
        }
    }
}
