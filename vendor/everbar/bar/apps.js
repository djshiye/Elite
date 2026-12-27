// SPDX-License-Identifier: GPL-2.0-or-later
// The apps and windows every taskbar shows. One set of signals for all screens; the taskbars are told once
// per frame at most, however much changed.
import Shell from 'gi://Shell';
import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';

import {Scope} from '../shared/scope.js';

export class Apps {
    constructor(options) {
        this.options = options;
        this.scope = new Scope();
        this.order = [];                // running apps, as the person dragged them
        this._listeners = new Set();
        this._focusListeners = new Set();
        this._system = Shell.AppSystem.get_default();
        this._tracker = Shell.WindowTracker.get_default();
        this._favorites = AppFavorites.getAppFavorites();

        const changed = this.changed = this.scope.beforeRedraw(() => {
            for (const l of [...this._listeners])
                l();
        });
        this._focusChanged = this.scope.beforeRedraw(() => {
            for (const l of [...this._focusListeners])
                l();
        });
        const {scope} = this;
        scope.connect(this._system, 'installed-changed', changed, 'app-state-changed', changed);
        scope.connect(this._favorites, 'changed', changed);
        scope.connect(global.display,
            'window-created', (_d, window) => {
                this._follow(window);
                changed();
            },
            'window-entered-monitor', () => this._screensMatter() && changed(),
            'window-left-monitor', () => this._screensMatter() && changed(),
            'notify::focus-window', () => this._focusChanged(),
            'window-demands-attention', changed, 'window-marked-urgent', changed);
        scope.connect(global.window_manager, 'switch-workspace', () => {
            if (options.get('isolate-workspaces'))
                changed();
            this._focusChanged();
        });
        for (const actor of global.get_window_actors())
            this._follow(actor.meta_window);
        options.watch(scope, ['show-favorites', 'show-favorites-all-monitors', 'show-running-apps', 'group-apps', 'show-window-titles',
            'group-apps-use-launchers', 'isolate-workspaces', 'isolate-monitors',
            'isolate-monitors-with-single-panel', 'multi-monitors'], changed);
    }

    _screensMatter() {
        return this.options.get('isolate-monitors');
    }

    _follow(window) {
        // What makes GNOME look again which app a window belongs to. Its own signal for that comes for each new title
        // too, which a terminal or a music player has all the time.
        this.scope.connect(window,
            'notify::wm-class', this.changed, 'notify::gtk-application-id', this.changed,
            'notify::skip-taskbar', this.changed,
            'workspace-changed', () => this.options.get('isolate-workspaces') && this.changed(),
            'notify::demands-attention', this.changed, 'notify::urgent', this.changed,
            'unmanaged', () => {
                this.scope.release(window);
                this.changed();
            });
    }

    onChanged(scope, fn) {
        this._listeners.add(fn);
        scope.add(() => this._listeners.delete(fn));
    }

    onFocus(scope, fn) {
        this._focusListeners.add(fn);
        scope.add(() => this._focusListeners.delete(fn));
    }

    get focusedApp() {
        return this._tracker.focus_app;
    }

    /** The window in front as the taskbar knows it: a dialog counts as the window it belongs to. */
    get focusWindow() {
        let window = global.display.focus_window;
        while (window?.skip_taskbar && window.get_transient_for())
            window = window.get_transient_for();
        return window;
    }

    appOf(window) {
        return this._tracker.get_window_app(window);
    }

    lookup(id) {
        return this._system.lookup_app(id);
    }

    /** Whether the taskbar of a screen shows only that screen's windows. `bars`: how many bars there are. */
    ownScreenOnly(bars) {
        return this.options.get('isolate-monitors') && (bars > 1 || this.options.get('isolate-monitors-with-single-panel'));
    }

    /** The windows of `app` a taskbar shows, last used first. monitor: a screen's index, or -1 for all of them. */
    recentWindowsOf(app, monitor = -1) {
        const here = this.options.get('isolate-workspaces') ? global.workspace_manager.get_active_workspace() : null;
        return app.get_windows().filter(w => !w.skip_taskbar && (monitor < 0 || w.get_monitor() === monitor) &&
            (!here || w.located_on_workspace(here)));
    }

    /** The same, oldest first: an order that doesn't change under the pointer. */
    windowsOf(app, monitor = -1) {
        return this.recentWindowsOf(app, monitor).sort((a, b) => a.get_stable_sequence() - b.get_stable_sequence());
    }

    /** {favorites: [app], running: [{app, windows}]} for one taskbar, running apps oldest first. */
    read(monitor, withFavorites) {
        const favorites = withFavorites ? this._favorites.getFavorites() : [];
        const running = this._system.get_running()
            .map(app => ({app, windows: this.windowsOf(app, monitor)}))
            .filter(r => r.windows.length)
            .sort((a, b) => a.windows[0].get_stable_sequence() - b.windows[0].get_stable_sequence());
        return {favorites, running};
    }

    isFavorite(id) {
        return this._favorites.isFavorite(id);
    }

    /** Apps GNOME only knows by their window can't be started again, so they can't be pinned. */
    canPin(app) {
        return !app.is_window_backed() && global.settings.is_writable('favorite-apps');
    }

    unpin(id) {
        this._favorites.removeFavorite(id);
    }

    pinAt(id, position) {
        if (this._favorites.isFavorite(id))
            this._favorites.moveFavoriteToPos(id, position);
        else
            this._favorites.addFavoriteAtPos(id, position);
    }

    reorder(order) {
        // Apps on other screens keep their place among themselves.
        this.order = [...order, ...this.order.filter(id => !order.includes(id))];
        this.changed();
    }

    destroy() {
        this.scope.dispose();
        this._listeners.clear();
        this._focusListeners.clear();
    }
}
