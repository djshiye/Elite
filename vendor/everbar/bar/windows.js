// SPDX-License-Identifier: GPL-2.0-or-later
// Which windows are near a bar. One set of signals for all bars, only while someone asks, and no polling.
import Meta from 'gi://Meta';

import {Scope} from '../shared/scope.js';
import {near} from './layout.js';

const NORMAL = [
    Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG, Meta.WindowType.UTILITY,
    Meta.WindowType.SPLASHSCREEN,
];

export class WindowWatch {
    constructor() {
        this._watches = new Set();
        this._scope = null;
    }

    /**
     * o: {monitor, rect() (the bar, stage pixels), mode, distance, changed(near)}
     * mode: ALL_WINDOWS, FOCUSED_WINDOWS (the window in front) or MAXIMIZED_WINDOWS
     * Returns {near, check(), stop()}.
     */
    watch(o) {
        const watch = {near: false, o, check: () => this._check(watch, false), stop: () => this._stop(watch)};
        this._watches.add(watch);
        if (!this._scope)
            this._start();
        this._check(watch, true);
        return watch;
    }

    _stop(watch) {
        this._watches.delete(watch);
        if (!this._watches.size) {
            this._scope?.dispose();
            this._scope = null;
        }
    }

    _start() {
        const scope = this._scope = new Scope();
        const queue = scope.beforeRedraw(() => {
            for (const w of [...this._watches])
                this._check(w, false);
        });
        const follow = window => {
            if (NORMAL.includes(window.get_window_type()))
                scope.connect(window, 'position-changed', queue, 'size-changed', queue, 'notify::minimized', queue,
                    'unmanaged', () => {
                        scope.release(window);
                        queue();
                    });
        };
        for (const actor of global.get_window_actors())
            follow(actor.meta_window);
        scope.connect(global.display,
            'window-created', (_d, window) => follow(window),
            'notify::focus-window', queue, 'restacked', queue, 'in-fullscreen-changed', queue);
        scope.connect(global.workspace_manager, 'active-workspace-changed', queue);
        scope.connect(global.window_manager, 'map', queue, 'destroy', queue);
    }

    _check(watch, quiet) {
        const {monitor, rect, mode, distance = 0, changed} = watch.o;
        const bar = rect();
        const focus = global.display.focus_window;
        const front = focus?.get_transient_for() ?? focus;
        const hit = window => {
            if (!window || window.minimized || !NORMAL.includes(window.get_window_type()) ||
                !window.showing_on_its_workspace() ||
                !window.located_on_workspace(global.workspace_manager.get_active_workspace()))
                return false;
            if (mode === 'MAXIMIZED_WINDOWS')
                return window.is_maximized() && window.get_monitor() === monitor;
            return near(bar, window.get_frame_rect(), distance);
        };
        const now = mode === 'FOCUSED_WINDOWS'
            ? hit(focus) || (front !== focus && hit(front))
            : global.get_window_actors().some(a => hit(a.meta_window));
        if (now === watch.near)
            return;
        watch.near = now;
        if (!quiet)
            changed(now);
    }

    destroy() {
        this._watches.clear();
        this._scope?.dispose();
        this._scope = null;
    }
}
