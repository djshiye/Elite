// SPDX-License-Identifier: GPL-2.0-or-later
// What a click, a number key or the scroll wheel does.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Volume from 'resource:///org/gnome/shell/ui/status/volume.js';
import * as WorkspaceSwitcherPopup from 'resource:///org/gnome/shell/ui/workspaceSwitcherPopup.js';

import {gnomeSettings} from '../shared/settings.js';
import {cycle} from './items.js';

const DOUBLE_CLICK_MS = 450;
const CYCLE_MEMORY_MS = 3000;
const MINIMIZE = Symbol('minimise');

const activate = window => window && Main.activateWindow(window);

/** Closes windows the way their own close button does. */
export function closeWindows(windows) {
    for (const w of windows) {
        if (w.can_close())
            w.delete(global.get_current_time());
    }
}

export class Actions {
    constructor(bar) {
        this.bar = bar;
        this._last = {key: '', time: 0};
        this._round = null;         // {app, list, at, time}: the windows a person is clicking through
        this._desktop = null;       // the windows "show desktop" minimised, by workspace
    }

    /**
     * task: {app, window (its own window, ungrouped), launcher, view (its bar), monitor (its screen's index, or -1),
     *        openPreview(), closePreview(), animateLaunch()}
     */
    click(task, button, modifiers) {
        const {options} = this.bar;
        const shift = (modifiers & Clutter.ModifierType.SHIFT_MASK) !== 0;
        const middle = button === Clutter.BUTTON_MIDDLE;
        if (modifiers & Clutter.ModifierType.CONTROL_MASK) {
            this.launch(task, {newWindow: true});
            return;
        }
        const now = GLib.get_monotonic_time() / 1000;
        const key = `${task.app.get_id()}/${button}`;
        const double = this._last.key === key && now - this._last.time < DOUBLE_CLICK_MS;
        this._last = double ? {key: '', time: 0} : {key, time: now};
        const action = options.get(middle
            ? shift ? 'shift-middle-click-action' : 'middle-click-action'
            : shift ? 'shift-click-action' : 'click-action');
        this.run(task, action, {double, forced: shift || middle});
    }

    /** forced: with Shift or the middle button, minimising doesn't need the app to be in front. */
    run(task, action, {double = false, forced = false} = {}) {
        const {app, window, monitor} = task;
        const {apps, options} = this.bar;
        const windows = apps.recentWindowsOf(app, monitor);
        if (task.launcher || !windows.length) {
            task.closePreview?.();
            // Its windows are on another screen or workspace: a new one here, instead of going there.
            this.launch(task, {here: task.launcher || monitor >= 0 || options.get('isolate-workspaces')});
            return;
        }
        if (action !== 'TOGGLE-SHOWPREVIEW' || window)
            task.closePreview?.();
        if (action === 'LAUNCH') {
            this.launch(task, {newWindow: true});
            return;
        }

        const overview = Main.overview.visible;
        const focus = apps.focusWindow;
        if (window) {
            if (action === 'QUIT')
                closeWindows([window]);
            else if (!overview && ['MINIMIZE', 'CYCLE-MIN', 'TOGGLE-SHOWPREVIEW', 'TOGGLE-CYCLE', 'TOGGLE-SPREAD'].includes(action) &&
                (window === focus || forced && action === 'MINIMIZE'))
                window.minimize();
            else
                activate(window);
            return;
        }

        const front = windows.includes(focus);
        const toggle = () => {
            if (front && !overview)
                focus.minimize();
            else
                activate(windows[0]);
        };
        switch (action) {
        case 'MINIMIZE':
            if (!overview || forced) {
                if (front || forced)
                    this._minimize(windows, double || !forced);
                else
                    this._raise(windows);
            } else {
                activate(windows[0]);
            }
            break;
        case 'CYCLE':
            this._cycle(task, windows, front, false);
            break;
        case 'CYCLE-MIN':
            this._cycle(task, windows, front, true);
            break;
        case 'TOGGLE-CYCLE':
            if (windows.length === 1)
                toggle();
            else
                this._cycle(task, windows, front, false);
            break;
        case 'TOGGLE-SHOWPREVIEW':
            if (overview) {
                activate(windows[0]);
            } else if (windows.length === 1) {
                task.closePreview?.();
                toggle();
            } else if (double) {
                task.closePreview?.();
                this._minimize(windows, true);
            } else {
                task.openPreview?.();
            }
            break;
        case 'TOGGLE-SPREAD':
            if (windows.length === 1)
                toggle();
            else
                this.bar.overview.spread(app, windows, task.view);
            return;
        case 'QUIT':
            closeWindows(windows);
            break;
        default:
            this._raise(windows);
        }
        if (overview)
            Main.overview.hide();
    }

    /** newWindow: always one more. here: one more if the app can, otherwise the one it has. */
    launch(task, {newWindow = false, here = false}) {
        const {app} = task;
        const running = app.state === Shell.AppState.RUNNING;
        task.animateLaunch?.();
        if ((newWindow || here) && running && app.can_open_new_window())
            app.open_new_window(-1);
        else if (newWindow && running)
            app.launch(0, -1, Shell.AppLaunchGpu.APP_PREF);
        else
            app.activate();
        Main.overview.hide();
    }

    _raise(windows) {
        const here = global.workspace_manager.get_active_workspace();
        activate(windows[0]);
        for (const w of windows.filter(x => x.located_on_workspace(here)).reverse())
            activate(w);
    }

    _minimize(windows, all) {
        const shown = windows.filter(w => w.showing_on_its_workspace() && w.can_minimize());
        for (const w of all ? shown : shown.slice(0, 1))
            w.minimize();
    }

    // The order of an app's windows changes with every one that comes to the front, so a round of clicks
    // keeps to the order it started with.
    _cycle(task, windows, front, minimize) {
        const now = GLib.get_monotonic_time() / 1000;
        const id = `${task.app.get_id()}/${task.monitor}/${minimize}`;
        // It is over once a person went to another window in between.
        const same = this._round?.id === id && now - this._round.time < CYCLE_MEMORY_MS &&
            (this._round.at === MINIMIZE || this._round.focus === this.bar.apps.focusWindow) &&
            this._round.windows.length === windows.length && windows.every(w => this._round.windows.includes(w));
        if (!same)
            this._round = front ? {id, windows, at: windows[0]} : {id, windows, at: null};
        const round = this._round;
        round.time = now;
        round.at = round.at === null ? windows[0] : cycle(minimize ? [...round.windows, MINIMIZE] : round.windows, round.at);
        if (round.at === MINIMIZE)
            this._minimize(windows, true);
        else
            activate(round.at);
        round.focus = this.bar.apps.focusWindow;
    }

    /** Scrolling over an app: its next or previous window comes to the front. */
    scrollWindows(windows, step) {
        const next = cycle(windows, this.bar.apps.focusWindow, step);
        if (next)
            activate(next);
    }

    scrollWorkspace(step) {
        const manager = global.workspace_manager;
        const next = manager.get_workspace_by_index(manager.get_active_workspace_index() + step);
        if (!next)
            return;
        next.activate(global.get_current_time());
        if (!this.bar.options.get('scroll-panel-show-ws-popup') || Main.overview.visible)
            return;
        const {wm} = Main;
        if (!wm._workspaceSwitcherPopup) {
            wm._workspaceSwitcherPopup = new WorkspaceSwitcherPopup.WorkspaceSwitcherPopup();
            wm._workspaceSwitcherPopup.connect('destroy', () => (wm._workspaceSwitcherPopup = null));
        }
        wm._workspaceSwitcherPopup.display(next.index());
    }

    /** Volume, with GNOME's own pop-up on the bar's screen. */
    scrollVolume(step, monitor) {
        const control = Volume.getMixerControl();
        const sink = control.get_default_sink();
        if (!sink)
            return;
        const full = control.get_vol_max_norm();
        // As much as the volume keys, and over 100 % for someone who allowed that in GNOME's settings.
        const most = gnomeSettings('org.gnome.desktop.sound')?.get_boolean('allow-volume-above-100-percent')
            ? control.get_vol_max_amplified() : full;
        const percent = gnomeSettings('org.gnome.settings-daemon.plugins.media-keys')?.get_int('volume-step') ?? 6;
        const wanted = sink.volume + step * full * percent / 100;
        const volume = Math.max(0, step > 0 ? Math.max(sink.volume, Math.min(most, wanted)) : wanted);
        sink.volume = volume;
        sink.push_volume();
        if (sink.is_muted !== (volume === 0))
            sink.change_is_muted(volume === 0);
        const level = volume / full;
        const name = level === 0 ? 'muted' : level < 0.34 ? 'low' : level < 0.67 ? 'medium' : level <= 1 ? 'high' : 'overamplified';
        const icon = new Gio.ThemedIcon({name: `audio-volume-${name}-symbolic`});
        Main.osdWindowManager.showOne(monitor, icon, null, level, most / full);
    }

    /** Minimises every window on the workspace, or brings back the ones it minimised. */
    toggleDesktop() {
        if (Main.overview.visible) {
            Main.overview.hide();
            return;
        }
        const here = global.workspace_manager.get_active_workspace();
        const windows = global.display.get_tab_list(Meta.TabList.NORMAL_ALL, here)
            .filter(w => !w.minimized && !w.skip_taskbar);
        if (windows.length) {
            // Bottom to top, so they come back in the same order.
            this._desktop = {workspace: here, windows: global.display.sort_windows_by_stacking(windows)};
            for (const w of windows)
                w.minimize();
            return;
        }
        const {_desktop} = this;
        this._desktop = null;
        if (_desktop?.workspace !== here)
            return;
        const alive = new Set(global.get_window_actors().map(a => a.meta_window));
        const back = _desktop.windows.filter(w => alive.has(w) && w.minimized);
        for (const w of back)
            w.unminimize();
        activate(back.at(-1));
    }

    /** Whether the next toggleDesktop() brings windows back. */
    get desktopShown() {
        const here = global.workspace_manager.get_active_workspace();
        return this._desktop?.workspace === here &&
            !global.display.get_tab_list(Meta.TabList.NORMAL_ALL, here).some(w => !w.minimized && !w.skip_taskbar);
    }
}
