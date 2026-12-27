// SPDX-License-Identifier: GPL-2.0-or-later
// Extension menu: a button on the bar with all extensions, to switch them on and off.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {MenuButton} from './button.js';

const ROLE = 'everbar-extensions';
const RESUME_TIME = 2000;       // in milliseconds

// When an extension is switched off, GNOME turns every extension that started after it off and on again, and that
// can be Everbar. A menu that was open then opens again as it was.
let interrupted = null;

export class ExtensionMenu {
    constructor(settings) {
        this._settings = settings;
    }

    enable() {
        this._button = new MenuButton(this._settings);
        Main.panel.addToStatusArea(ROLE, this._button);
        const before = interrupted;
        interrupted = null;
        if (before && Date.now() - before.time < RESUME_TIME)
            this._button.resume(before.view);
    }

    disable() {
        const view = this._button?.interruptedView();
        interrupted = view ? {view, time: Date.now()} : null;
        this._button?.destroy();
        this._button = null;
    }
}
