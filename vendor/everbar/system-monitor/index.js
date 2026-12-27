// SPDX-License-Identifier: GPL-2.0-or-later
// System monitor: how busy the processor is, how full the memory and how warm the computer, on the bar.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {MonitorButton} from './button.js';
import {Reader} from './reader.js';

const ROLE = 'everbar-system-monitor';
const FIRST = 500;          // the processor's share needs two readings, in milliseconds

export class SystemMonitor {
    constructor(settings, host) {
        this._settings = settings;
        this._host = host;
    }

    enable() {
        this._scope = new Scope();
        this._reader = new Reader();
        this._button = new MonitorButton(this._settings, () => this._host.openPreferences());
        Main.panel.addToStatusArea(ROLE, this._button);
        this._scope.settings(this._settings, ['interval'], () => this._plan(0));
        this._read().then(() => this._plan(FIRST));
    }

    disable() {
        this._scope.dispose();
        this._reader.stop();
        this._button.destroy();
        this._reader = this._button = null;
    }

    _plan(ms) {
        if (!this._scope.alive)
            return;
        this._scope.cancel(this._timer);
        // The next reading waits for this one, so a slow sensor never makes them pile up.
        this._timer = this._scope.timeout(ms, () => {
            this._read().then(() => this._plan(this._settings.get_int('interval') * 1000));
        });
    }

    async _read() {
        const reader = this._reader;
        const numbers = await reader.read();
        if (this._reader === reader)
            this._button.show_(numbers);
    }
}
