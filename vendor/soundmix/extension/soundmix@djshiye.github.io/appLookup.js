// SPDX-License-Identifier: Apache-2.0
//
// Finds the installed app behind an audio stream, for its proper name and
// icon. Looking an app up means several searches through the app list, and the
// popup asks again on every volume change, so answers are remembered.

import Gio from 'gi://Gio';
import Shell from 'gi://Shell';

const CACHE_LIMIT = 64;

export class AppLookup {
    constructor() {
        this._cache = new Map();
        this._appSystem = Shell.AppSystem.get_default();
        // Installing or removing an app can change any answer.
        this._installedId = this._appSystem.connect('installed-changed',
            () => this._cache.clear());
    }

    destroy() {
        this._appSystem.disconnect(this._installedId);
        this._cache.clear();
    }

    /**
     * @param {import('./grouping.js').AppInfo} info
     * @returns {{gicon: Gio.Icon, name: string}} the same object for as long
     *     as the app is described the same way
     */
    find(info) {
        const identity = [info.appId, info.key, info.iconName, info.appName].join('\n');
        let found = this._cache.get(identity);
        if (!found) {
            const app = this._search(info);
            found = {
                gicon: app?.get_icon() ?? new Gio.ThemedIcon({
                    names: [info.iconName, 'audio-x-generic'].filter(Boolean),
                }),
                name: app?.get_name() || info.appName,
            };
            if (this._cache.size >= CACHE_LIMIT)
                this._cache.clear();
            this._cache.set(identity, found);
        }
        return found;
    }

    _search(info) {
        for (const candidate of [info.appId, info.key, info.iconName, info.appName]) {
            if (!candidate)
                continue;
            const app = this._appSystem.lookup_app(`${candidate}.desktop`) ??
                this._appSystem.lookup_desktop_wmclass(candidate) ??
                this._appSystem.lookup_startup_wmclass(candidate);
            if (app)
                return app;
        }
        return null;
    }
}
