// Writes the first-run pinned apps (core/firstRun.ts) into a truly fresh profile, once.
//
// "Truly fresh" means no Spawn key holds a user value at all, so a profile that has ever been touched (even only
// by an update's bookkeeping) keeps its menu exactly as it was. Called before any service starts.
//
// Public API:
//   seedFreshProfile(settings, probe?): boolean   true when pinned-apps was written
//   realProbe: AppProbe                            the installed apps and the default browser (also used by Reset All Settings)

import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix?version=2.0';

import {type AppProbe, freshPins} from './firstRun.js';
import type {SpawnSettings} from './settings.js';

export const realProbe: AppProbe = {
    has: id => GioUnix.DesktopAppInfo.new(id) !== null,
    defaultBrowser: () => Gio.AppInfo.get_default_for_uri_scheme('https')?.get_id() ?? null,
};

export function isFreshProfile(settings: SpawnSettings): boolean {
    const raw = settings.raw;
    const schema = raw.settings_schema;
    if (!schema)
        return false;
    return schema.list_keys().every(key => raw.get_user_value(key) === null);
}

export function seedFreshProfile(settings: SpawnSettings, probe: AppProbe = realProbe): boolean {
    if (!isFreshProfile(settings))
        return false;
    const pins = freshPins(probe);
    if (pins.length === 0)
        return false;
    settings.set('pinned-apps', pins.map(id => ({id})));
    return true;
}
