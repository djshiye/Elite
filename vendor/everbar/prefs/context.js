// SPDX-License-Identifier: GPL-2.0-or-later
// What every page of the settings window shares: the settings, the window, the screens and
// which screen is being set up. It lets go of its signals when the window closes.
import {keptSettings} from '../shared/settings.js';

export class Context {
    constructor(preferences, window) {
        this.settings = keptSettings(preferences.metadata['settings-schema'], () => preferences.getSettings());
        this.metadata = preferences.metadata;
        this.dir = preferences.dir;
        this.window = window;
        /** Connected screens; [] until GNOME answers, or if it can't. */
        this.screens = [];
        /** The screen being set up, or null for all of them. */
        this.scope = null;
        this._handlers = [];
        this._screenListeners = [];
        window.connect('close-request', () => {
            this.destroy();
            return false;
        });
    }

    /** Calls `update` now, and again whenever one of `keys` changes. */
    watch(keys, update) {
        for (const key of keys)
            this._handlers.push([this.settings, this.settings.connect(`changed::${key}`, () => update())]);
        update();
    }

    /** Calls `update` now, and when the screens or the screen being set up change. */
    onScreens(update) {
        this._screenListeners.push(update);
        update();
    }

    /** Both of the above: for what depends on stored values and on the screens. */
    watchScreens(keys, update) {
        this.watch(keys, update);
        this._screenListeners.push(update);
    }

    screensChanged() {
        for (const update of this._screenListeners)
            update();
    }

    destroy() {
        for (const [settings, id] of this._handlers.splice(0))
            settings.disconnect(id);
        this._screenListeners = [];
    }

    /** The same window with other settings, for the rows of another part. */
    withSettings(settings) {
        const other = Object.create(this);
        other.settings = settings;
        return other;
    }
}
