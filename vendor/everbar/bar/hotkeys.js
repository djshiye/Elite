// SPDX-License-Identifier: GPL-2.0-or-later
// Super+1...0 open the apps on the taskbar, with their numbers on the icons while you do.
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {gnomeSettings} from '../shared/settings.js';
import {cycle} from './items.js';

const COUNT = 10;
const LET_GO_MS = 30;
const MODES = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW;
const GNOME_KEYS = 'org.gnome.shell.keybindings';
const {SHIFT_MASK, CONTROL_MASK} = Clutter.ModifierType;

export class Hotkeys {
    constructor(bar) {
        this.bar = bar;
        this.options = bar.options;
        this.scope = new Scope();
        this._own = [];
        this._labels = [];
        this.options.watch(this.scope, ['hot-keys', 'shortcut-num-keys', 'hotkey-prefix-text'],
            this.scope.beforeRedraw(() => this._setUp()));
        this.options.watch(this.scope, ['hotkeys-overlay-combo'], () => this._updateOverlay());
        this._add('intellihide-key-toggle', () => bar.views.forEach(v => v.hiding.toggle()), false);
        this._add('shortcut', () => this._flash(this.options.get('shortcut-timeout'), true), false);
        // Some thirty shortcuts: not while the bar is being made.
        this.scope.timeout(0, () => this._setUp());
    }

    _add(name, handler, numbered = true) {
        Main.wm.addKeybinding(name, this.options.settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, MODES, handler);
        if (numbered)
            this._own.push(name);
        else
            this.scope.add(() => Main.wm.removeKeybinding(name));
    }

    // GNOME has Super+1...9 for its dash. They are taken over while the bar uses them, and given back.
    _setGnomeKeys(on) {
        if (on === (this._gnomeKeys ?? true))
            return;
        this._gnomeKeys = on;
        const settings = on ? gnomeSettings(GNOME_KEYS) : null;
        for (const [name, handler] of [['switch-to-application', '_switchToApplication'],
            ['open-new-window-application', '_openNewApplicationWindow']]) {
            for (let i = 1; i <= 9; i++) {
                if (on)
                    Main.wm.addKeybinding(`${name}-${i}`, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, MODES,
                        Main.wm[handler].bind(Main.wm));
                else
                    Main.wm.removeKeybinding(`${name}-${i}`);
            }
        }
    }

    _setUp() {
        this._clear();
        if (!this.options.get('hot-keys')) {
            this._setGnomeKeys(true);
            return;
        }
        // With Super+Alt, Super+1...9 stay GNOME's.
        const prefix = this.options.get('hotkey-prefix-text');
        this._setGnomeKeys(prefix !== 'Super');
        const which = this.options.get('shortcut-num-keys');
        const rows = [...which !== 'NUM_KEYPAD' ? [''] : [], ...which !== 'NUM_ROW' ? ['kp-'] : []];
        for (const row of rows) {
            for (const [kind, modifiers] of [['app-hotkey-', 0], ['app-shift-hotkey-', SHIFT_MASK], ['app-ctrl-hotkey-', CONTROL_MASK]]) {
                for (let i = 0; i < COUNT; i++) {
                    const name = `${kind}${row}${i + 1}`;
                    this._setPrefix(name, prefix);
                    this._add(name, () => this._press(i, modifiers));
                }
            }
        }
        this._updateOverlay();
    }

    // Every shortcut is a setting of its own. They follow the chosen prefix; one that a person changed stays.
    _setPrefix(name, prefix) {
        const {settings} = this.options;
        const usual = settings.get_default_value(name).deepUnpack();
        const withAlt = usual.map(keys => keys.replace('<Super>', '<Super><Alt>'));
        const now = settings.get_strv(name).join();
        if (prefix === 'SuperAlt' && now === usual.join())
            settings.set_strv(name, withAlt);
        else if (prefix === 'Super' && now === withAlt.join())
            settings.reset(name);
    }

    _clear() {
        for (const name of this._own)
            Main.wm.removeKeybinding(name);
        this._own = [];
        this._hideNumbers();
    }

    /** The taskbar the numbers mean: the one where the person is, when each shows its own windows. */
    get _view() {
        const {views, primary, apps} = this.bar;
        const here = apps.ownScreenOnly(views.length) || !this.options.get('show-favorites-all-monitors')
            ? views.find(v => v.screen.index === global.display.get_current_monitor()) : null;
        return here && apps.ownScreenOnly(views.length) ? here : primary;
    }

    /**
     * What the numbers count on a taskbar, in order: [{key, buttons}]. With a button for each window and no separate
     * launchers, an app's windows share one number.
     */
    _numbered(view) {
        const {buttons} = view.taskbar;
        if (this.options.grouped || this.options.get('group-apps-use-launchers'))
            return buttons.map(b => ({key: b.key, buttons: [b]}));
        const byApp = new Map();
        for (const b of buttons)
            byApp.set(b.app, [...byApp.get(b.app) ?? [], b]);
        return [...byApp].map(([app, list]) => ({key: app.get_id(), buttons: list}));
    }

    _press(index, modifiers) {
        const view = this._view;
        const buttons = view ? this._numbered(view)[index]?.buttons : null;
        const button = buttons?.[0];
        if (this.options.get('hotkeys-overlay-combo') === 'TEMPORARILY')
            this._flash(this.options.get('overlay-timeout'));
        if (!button)
            return;
        const {taskbar} = view, {bar} = this;
        if (this.options.get('shortcut-previews') && button.windows.length > 1 && !modifiers) {
            this._choose(button);
            return;
        }
        const task = taskbar.taskOf(button);
        if (buttons.length > 1 && !modifiers) {
            bar.actions.run({...task, window: null}, 'CYCLE');
            return;
        }
        const action = this.options.get(modifiers & SHIFT_MASK ? 'shift-click-action' : 'click-action');
        if (modifiers & CONTROL_MASK)
            bar.actions.launch(task, {newWindow: true});
        else
            bar.actions.run(task, action, {forced: (modifiers & SHIFT_MASK) !== 0});
    }

    // The windows come up; pressing the number again goes to the next, and letting go of the keys opens it.
    _choose(button) {
        const {previews, apps} = this.bar;
        const again = this._choosing === button && previews.button === button;
        previews.openFor(button);
        const {windows} = button;
        const at = again ? this._chosen : windows.includes(apps.focusWindow) ? apps.focusWindow : null;
        this._chosen = at ? cycle(windows, at) : apps.recentWindowsOf(button.app, button.taskbar.monitorFilter)[0];
        this._choosing = button;
        previews.highlight(this._chosen);
        if (this._letGo)
            return;
        // GNOME tells nobody when Super goes up during a shortcut; its Alt+Tab asks for it like this as well.
        this._letGo = this.scope.timeout(LET_GO_MS, () => {
            const open = previews.button === this._choosing;
            if (open && (global.get_pointer()[2] & Clutter.ModifierType.MOD4_MASK))
                return true;
            this._letGo = 0;
            const window = this._choosing.windows.includes(this._chosen) ? this._chosen : null;
            this._choosing = this._chosen = null;
            if (open) {
                previews.close();
                if (window)
                    Main.activateWindow(window);
            }
            return false;
        });
    }

    // ---- the numbers on the icons -----------------------------------------

    _updateOverlay() {
        this._hideNumbers();
        if (this.options.get('hot-keys') && this.options.get('hotkeys-overlay-combo') === 'ALWAYS')
            this._showNumbers();
    }

    _flash(ms, reveal = false) {
        const always = this.options.get('hotkeys-overlay-combo') === 'ALWAYS';
        this._showNumbers();
        const views = this._shownOn();
        for (const v of views)
            v.hiding.revealAndHold(1);
        this._hideLater = this.scope.cancel(this._hideLater);
        this._hideLater = this.scope.timeout(ms, () => {
            this._hideLater = 0;
            if (!always)
                this._hideNumbers();
            for (const v of views.filter(x => this.bar.views.includes(x)))
                v.hiding.release(1);
        });
        return reveal;
    }

    _shownOn() {
        return this.options.get('shortcut-overlay-on-secondary') ? this.bar.views : [this._view].filter(Boolean);
    }

    _showNumbers() {
        this._hideNumbers();
        const acting = this._view;
        const own = this.bar.apps.ownScreenOnly(this.bar.views.length);
        for (const view of this._shownOn()) {
            // The numbers are those of the bar the keys work on: the same app has the same number everywhere.
            const mine = this._numbered(view);
            const numbers = own || view === acting ? mine : this._numbered(acting);
            for (const [i, {key}] of numbers.slice(0, COUNT).entries()) {
                const button = mine.find(n => n.key === key)?.buttons[0];
                if (!button)
                    continue;
                const label = new St.Label({
                    style_class: 'everbar-number', text: String((i + 1) % 10), x_expand: true, y_expand: true,
                    x_align: Clutter.ActorAlign.START, y_align: Clutter.ActorAlign.START,
                });
                button._container.add_child(label);
                label.connect('destroy', () => (this._labels = this._labels.filter(l => l !== label)));
                this._labels.push(label);
            }
        }
    }

    _hideNumbers() {
        for (const label of [...this._labels])
            label.destroy();
        this._labels = [];
    }

    /** The buttons of a taskbar changed: so do the numbers, if they are up. */
    refresh() {
        if (this._labels.length)
            this._showNumbers();
    }

    destroy() {
        this._clear();
        this._setGnomeKeys(true);
        this.scope.dispose();
    }
}
