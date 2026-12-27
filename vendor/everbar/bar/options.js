// SPDX-License-Identifier: GPL-2.0-or-later
// The settings as plain values: read once, kept until they change, one connection for all of them.

/**
 * What these are in the schema. The stylesheet, or a theme on top of it, has looks of its own for them, which stay
 * until somebody chose a value.
 */
export const THEMED = {
    'highlight-appicon-hover-border-radius': 8,
    'highlight-appicon-hover-background-color': 'rgba(255,255,255,0.10)',
    'highlight-appicon-pressed-background-color': 'rgba(255,255,255,0.18)',
    'focus-highlight-color': '#ffffff',
    'focus-highlight-opacity': 10,
    'window-preview-title-font-size': 14,
};

export class Options {
    constructor(settings) {
        this.settings = settings;
        this._values = new Map();
        this._chosen = new Map();
        this._watchers = new Set();
        this._id = settings.connect('changed', (_s, key) => {
            this._values.delete(key);
            this._chosen.delete(key);
            for (const w of [...this._watchers]) {
                if (w.keys.has(key))
                    w.callback(key);
            }
        });
    }

    get(key) {
        let value = this._values.get(key);
        if (value === undefined) {
            value = this.settings.get_value(key).recursiveUnpack();
            this._values.set(key, value);
        }
        return value;
    }

    /** Whether somebody chose this value: the person, or their system with a default of its own, as Elite has. */
    isChosen(key) {
        let chosen = this._chosen.get(key);
        if (chosen === undefined) {
            chosen = this.settings.get_user_value(key) !== null ||
                this.settings.get_default_value(key).unpack() !== THEMED[key];
            this._chosen.set(key, chosen);
        }
        return chosen;
    }

    /** One button for all windows of an app. With names on the bar every window has its own. */
    get grouped() {
        return this.get('group-apps') && !this.get('show-window-titles');
    }

    /** How wide the name of a window gets, in the settings' px. 0: icons alone. */
    get titleWidth() {
        // A width of 0 is how Dash to Panel switched names off; here the switch decides.
        return this.get('show-window-titles') ? this.get('group-apps-label-max-width') || 160 : 0;
    }

    /** Several keys at once, as an object. */
    pick(...keys) {
        return Object.fromEntries(keys.map(k => [k, this.get(k)]));
    }

    /** Runs `callback(key)` when one of `keys` changes, until `scope` ends. */
    watch(scope, keys, callback) {
        const watcher = {keys: new Set(keys), callback};
        this._watchers.add(watcher);
        scope.add(() => this._watchers.delete(watcher));
    }

    destroy() {
        this.settings.disconnect(this._id);
        this._watchers.clear();
        this._values.clear();
        this._chosen.clear();
    }
}
