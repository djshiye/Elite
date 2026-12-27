// SPDX-License-Identifier: GPL-2.0-or-later
// Desktop tweaks: show, hide and move parts of GNOME.
//
// Each tweak is {keys, apply(tweak)}: its settings, and what it does to GNOME, all of it through `tweak` (tweak.js).
// When one of its settings changes it is undone and applied again. With the settings as they come, it does nothing.
import {behaviour} from './behaviour.js';
import {overview} from './overview.js';
import {topBar} from './topBar.js';
import {Tweak} from './tweak.js';

const TWEAKS = [...topBar, ...overview, ...behaviour];

export class DesktopTweaks {
    constructor(settings, host) {
        this._settings = settings;
        this._host = host;
    }

    enable() {
        const hasBar = this._host.runs('bar');
        this._applied = new Map();
        for (const tweak of TWEAKS.filter(t => !(t.barHasIt && hasBar))) {
            this._apply(tweak);
            this._settings.connectObject(...tweak.keys.flatMap(k => [`changed::${k}`, () => this._apply(tweak)]), this);
        }
    }

    disable() {
        this._settings.disconnectObject(this);
        for (const applied of [...this._applied.values()].reverse())
            applied.dispose();
        this._applied = null;
    }

    _apply(tweak) {
        this._applied.get(tweak)?.dispose();
        const applied = new Tweak(this._settings);
        this._applied.set(tweak, applied);
        try {
            tweak.apply(applied);
        } catch (e) {
            // One that GNOME has no room for any more doesn't keep the others from working.
            console.error(`Everbar: the tweak ${tweak.keys[0]} failed: ${e}\n${e.stack}`);
            applied.dispose();
        }
    }
}
