// SPDX-License-Identifier: GPL-2.0-or-later
// Keep awake: a switch in Quick Settings that stops the screen from going dark and the computer from sleeping, for a
// while or until it is turned off. Locking the screen lets go: then it may go dark, and the switch is back afterwards.
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import GObject from 'gi://GObject';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';
import {formatTime} from 'resource:///org/gnome/shell/misc/dateUtils.js';

import {ownIcon} from '../shared/icons.js';
import {Scope} from '../shared/scope.js';
import {Inhibitor} from './inhibitor.js';
import {CHOICES, FOREVER, OFF, endOf, flagsFor, isOn, nextLook} from './times.js';

const NOTHING = {end: OFF, minutes: null};
let beforeLock = NOTHING;

const Indicator = GObject.registerClass(class EverbarAwakeIndicator extends SystemIndicator {
    _init() {
        super._init();
        this.icon = this._addIndicator();
    }
});

export class KeepAwake {
    constructor(settings, host) {
        this._settings = settings;
        this._host = host;
    }

    enable() {
        this._scope = new Scope();
        this._inhibitor = new Inhibitor('Everbar', 'Keep Awake is on');
        this._timer = 0;
        this._end = beforeLock.end;
        this._minutes = beforeLock.minutes;
        beforeLock = NOTHING;

        this._build();
        this._scope.settings(this._settings, ['keep-screen-on', 'when-fullscreen', 'show-indicator'], () => this._update());
        this._scope.connect(global.display, 'in-fullscreen-changed', () => this._update());
        Main.wm.addKeybinding('toggle-shortcut', this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, () => this._toggledByKeys());
        this._scope.add(() => Main.wm.removeKeybinding('toggle-shortcut'));
        this._update();
    }

    disable() {
        beforeLock = Main.sessionMode.isLocked ? {end: this._end, minutes: this._minutes} : NOTHING;
        this._scope.dispose();
        this._inhibitor.set(0);
        this._indicator.quickSettingsItems.forEach(item => item.destroy());
        this._indicator.destroy();
        this._indicator = this._toggle = null;
    }

    _build() {
        const gicon = ownIcon('keep-awake');
        this._indicator = new Indicator();
        this._indicator.icon.gicon = gicon;
        this._toggle = new QuickMenuToggle({title: 'Keep Awake', gicon, menuButtonAccessibleName: 'How long to keep awake'});
        this._toggle.connect('clicked', () => this.keep(this._isOn ? null : FOREVER));
        this._items = CHOICES.map(([minutes, title]) => {
            const item = new PopupMenu.PopupMenuItem(title);
            item.connect('activate', () => this.keep(minutes));
            this._toggle.menu.addMenuItem(item);
            return [minutes, item];
        });
        this._toggle.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._toggle.menu.addAction('Settings', () => {
            Main.panel.closeQuickSettings();
            this._host.openPreferences();
        });
        this._indicator.quickSettingsItems.push(this._toggle);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    get _isOn() {
        return isOn(this._end, Date.now());
    }

    /** Keeps awake for so many minutes; null turns it off. */
    keep(minutes) {
        this._minutes = minutes;
        this._end = minutes === null ? OFF : endOf(minutes, Date.now());
        this._update();
    }

    _toggledByKeys() {
        this.keep(this._isOn ? null : FOREVER);
        Main.osdWindowManager.showAll(ownIcon('keep-awake'), this._isOn ? 'Keep Awake is on' : 'Keep Awake is off', null, null);
    }

    _update() {
        this._scope.cancel(this._timer);
        const now = Date.now();
        const byHand = this._isOn;
        if (!byHand)
            this._end = OFF;
        else if (this._end !== FOREVER)
            this._timer = this._scope.timeout(nextLook(this._end, now), () => this._update());
        const byFullscreen = this._settings.get_boolean('when-fullscreen') &&
            Main.layoutManager.monitors.some(monitor => monitor.inFullscreen);
        const isWanted = byHand || byFullscreen;
        const keepsScreen = this._settings.get_boolean('keep-screen-on');

        this._toggle.checked = byHand;
        this._toggle.subtitle = byHand
            ? this._end === FOREVER ? 'On' : `Until ${formatTime(new Date(this._end), {timeOnly: true})}`
            : byFullscreen ? 'For the full-screen app' : null;
        this._toggle.menu.setHeader(this._toggle.gicon, 'Keep Awake',
            keepsScreen ? 'Screen stays on, no sleep' : 'No sleep, but the screen may go dark');
        for (const [minutes, item] of this._items)
            item.setOrnament(byHand && minutes === this._minutes ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
        this._indicator.icon.visible = isWanted && this._settings.get_boolean('show-indicator');
        this._inhibitor.set(flagsFor({isWanted, keepsScreen})).then(isDone => {
            if (!isDone && this._toggle && this._isOn) {
                this.keep(null);
                Main.notify('Keep Awake couldn’t be turned on', 'GNOME didn’t answer. Try again after you log in again.');
            }
        });
    }
}
