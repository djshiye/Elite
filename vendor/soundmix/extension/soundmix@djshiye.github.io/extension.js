// SPDX-License-Identifier: Apache-2.0
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Mixer} from './backend.js';
import {SoundMixIndicator} from './indicator.js';
import {MeterMicIndicatorFix} from './micIndicator.js';

const SHORTCUT_KEY = 'toggle-popup';

export default class SoundMixExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._mixer = new Mixer();
        this._indicator = new SoundMixIndicator(this, this._mixer, this._settings);
        Main.panel.addToStatusArea(this.uuid, this._indicator, 0, 'right');
        this._micFix = new MeterMicIndicatorFix(this._mixer);

        Main.wm.addKeybinding(
            SHORTCUT_KEY,
            this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP,
            () => this._indicator.menu.toggle());
    }

    disable() {
        Main.wm.removeKeybinding(SHORTCUT_KEY);
        this._micFix?.destroy();
        this._micFix = null;
        this._indicator?.destroy();
        this._indicator = null;
        this._mixer?.destroy();
        this._mixer = null;
        this._settings = null;
    }
}
