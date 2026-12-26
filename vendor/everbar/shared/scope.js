// SPDX-License-Identifier: GPL-2.0-or-later
// A Scope owns signals, timers and undo steps, and lets go of all of them at once.
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';

export class Scope {
    constructor() {
        this._objects = new Set();
        this._sources = new Set();
        this._laters = new Set();
        this._undo = [];
        this.alive = true;
    }

    /** connect(object, 'signal', cb, 'signal 2', cb2...): let go of with the scope or the object. */
    connect(object, ...args) {
        object.connectObject(...args, this);
        this._objects.add(object);
        return this;
    }

    /** The same callback for several keys of a Gio.Settings. */
    settings(settings, keys, callback) {
        this.connect(settings, ...keys.flatMap(k => [`changed::${k}`, () => callback(k)]));
        return this;
    }

    release(object) {
        if (!this._objects.delete(object))
            return;
        object.disconnectObject(this);
    }

    /** Runs `fn` when the scope ends, last one first. */
    add(fn) {
        this._undo.push(fn);
        return this;
    }

    /** Runs `fn` after `ms`; again and again while it returns true. Returns a handle for cancel(). */
    timeout(ms, fn) {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(0, ms), () => {
            if (fn() === true)
                return GLib.SOURCE_CONTINUE;
            this._sources.delete(id);
            return GLib.SOURCE_REMOVE;
        });
        this._sources.add(id);
        return id;
    }

    cancel(id) {
        if (id && this._sources.delete(id))
            GLib.source_remove(id);
        return 0;
    }

    /** Returns a function that runs `fn` once, just before the next frame, however often it is called. */
    beforeRedraw(fn) {
        let id = 0;
        return () => {
            if (id || !this.alive)
                return;
            id = global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
                this._laters.delete(id);
                id = 0;
                if (this.alive)
                    fn();
                return GLib.SOURCE_REMOVE;
            });
            this._laters.add(id);
        };
    }

    dispose() {
        if (!this.alive)
            return;
        this.alive = false;
        for (const id of this._sources)
            GLib.source_remove(id);
        this._sources.clear();
        for (const id of this._laters)
            global.compositor.get_laters().remove(id);
        this._laters.clear();
        for (const object of this._objects)
            object.disconnectObject(this);
        this._objects.clear();
        for (const fn of this._undo.reverse()) {
            try {
                fn();
            } catch (e) {
                console.error(`Everbar: ${e}\n${e?.stack ?? ''}`);
            }
        }
        this._undo = [];
    }
}
