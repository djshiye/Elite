// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME's overview with a bar at the edge: no second row of apps in it, room for the bar, the desktop instead of
// the overview at login, and the hot corner where the bar is.
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {ControlsState} from 'resource:///org/gnome/shell/ui/overviewControls.js';
import {Workspace} from 'resource:///org/gnome/shell/ui/workspace.js';
import {SecondaryMonitorDisplay, WorkspacesDisplay, WorkspacesView} from 'resource:///org/gnome/shell/ui/workspacesView.js';

import {giveBackStart, startOnDesktop} from '../shared/login.js';
import {Scope} from '../shared/scope.js';

const CHANGED_KEY = 'changed-start-in-overview';
const WIDEST = 0.92;        // of the room for the desktop in the overview: as much as GNOME uses without a bar

// GNOME makes the desktop as high as `box`. Beside a bar at the side it could get too wide for what is left there.
function fitWide(box, ratio) {
    const [width, height] = box.get_size();
    const most = Math.round(width * WIDEST / ratio);
    if (height > most) {
        box.y1 += Math.round((height - most) / 2);
        box.y2 = box.y1 + most;
    }
}

export class Overview {
    constructor(bar) {
        this.bar = bar;
        this.options = bar.options;
        this.scope = new Scope();
        this._inject = new InjectionManager();
        this._left = 0;         // the room it leaves for a bar at the left
        const {scope, options} = this;

        this._controls = Main.overview._overview._controls;
        this._style = this._controls.style;
        this._setStart();
        options.watch(scope, ['hide-overview-on-startup'], () => this._setStart());
        options.watch(scope, ['stockgs-keep-dash'], () => this.update());
        options.watch(scope, ['overview-click-to-exit'], () => this._setClickToExit());
        this._setClickToExit();
        this._isolate();
        this._setEscape();
        this._makeRoom();
        this._followScreen();
        scope.connect(Main.overview, 'hidden', () => {
            this._only = null;
            this.showOn(null);
        });
        scope.connect(Main.layoutManager, 'monitors-changed', () => this.showOn(null));
    }

    // ---- the screen it opens on -------------------------------------------

    /**
     * The next overview opens on this bar's screen, until it is closed. null: on GNOME's main screen, as usual.
     * With the overview open already it stays where it is.
     */
    showOn(view) {
        if (view && Main.overview.visible)
            return;
        const main = Main.layoutManager.primaryIndex;
        const index = view?.screen.index ?? main;
        if (index === (this._screen ?? main))
            return;
        this._screen = index === main ? null : index;
        const place = Main.overview._overview.get_constraints().find(c => c instanceof Layout.MonitorConstraint);
        if (this._screen === null)
            place?.set({primary: true});
        else
            place?.set({index});
        this._controls._thumbnailsBox.setMonitorIndex(index);
        this._controls.layout_manager._updateWorkAreaBox();
        this.update();
    }

    /** The grid of all apps on this bar's screen, also when the overview is open on another one. */
    showApps(view) {
        if (Main.overview.visible && this.screen !== view.screen.index) {
            Main.overview.connectObject('hidden', () => {
                Main.overview.disconnectObject(this);
                this.showOn(view);
                Main.overview.showApps();
            }, this);
            Main.overview.hide();
            return;
        }
        this.showOn(view);
        Main.overview.showApps();
    }

    /** The screen the overview is on, or comes up on. */
    get screen() {
        return this._screen ?? Main.layoutManager.primaryIndex;
    }

    // GNOME asks for the main screen wherever the overview is built. While it does, it gets the chosen one.
    _asMain(fn) {
        const {layoutManager} = Main;
        const {primaryIndex, primaryMonitor} = layoutManager;
        const monitor = layoutManager.monitors[this._screen ?? -1];
        if (!monitor)
            return fn();
        layoutManager.primaryIndex = this._screen;
        layoutManager.primaryMonitor = monitor;
        try {
            return fn();
        } finally {
            Object.assign(layoutManager, {primaryIndex, primaryMonitor});
        }
    }

    _followScreen() {
        const overview = this;
        const wrap = original => function (...args) {
            return overview._asMain(() => original.apply(this, args));
        };
        for (const [owner, name] of [
            [WorkspacesDisplay, '_updateWorkspacesViews'], [WorkspacesDisplay, 'setPrimaryWorkspaceVisible'],
            [WorkspacesView, '_getInitialBoxes'],
        ])
            this._inject.overrideMethod(owner.prototype, name, wrap);
    }

    // ---- room for a bar that hides ----------------------------------------

    // Such a bar keeps no room free on the desktop, but it does show in the overview.
    _makeRoom() {
        const overview = this;
        const {prototype} = this._controls.layout_manager.constructor;
        const above = () => {
            const view = overview.bar.views?.find(v => v.screen.index === overview.screen);
            return view?.edge === 'TOP' && view.hiding?.enabled && view.geometry ? view.geometry.strip.height : 0;
        };
        this._inject.overrideMethod(prototype, '_updateWorkAreaBox', original => function () {
            overview._asMain(() => original.call(this));
            const room = above();
            if (room)
                this._workAreaBox.set_origin(this._workAreaBox.x1, this._workAreaBox.y1 + room);
            this._everbarRoom = room;
        });
        // The desktop itself, which the animation starts from, has no such room.
        this._inject.overrideMethod(prototype, '_computeWorkspacesBoxForState', original => function (state, ...args) {
            const box = original.call(this, state, ...args);
            if (state === ControlsState.HIDDEN)
                box.set_origin(box.x1 - overview._left, box.y1 - (this._everbarRoom ?? 0));
            else if (state === ControlsState.WINDOW_PICKER && overview._beside)
                fitWide(box, this._workAreaBox.get_width() / this._workAreaBox.get_height());
            return box;
        });
        const {layout_manager: layout} = this._controls;
        this.scope.add(() => layout._updateWorkAreaBox());
        // The desktops shown on the other screens.
        this._inject.overrideMethod(SecondaryMonitorDisplay.prototype, '_getWorkspacesBoxForState', original => function (state, ...args) {
            const box = original.call(this, state, ...args);
            const view = overview.bar.views?.find(v => v.screen.index === this._monitorIndex);
            if (state === ControlsState.HIDDEN || !view?.hiding?.enabled || !view.geometry)
                return box;
            const {width, height} = view.geometry.strip;
            const {TOP = 0, BOTTOM = 0, LEFT = 0, RIGHT = 0} = {[view.edge]: view.vertical ? width : height};
            box.x1 += LEFT;
            box.x2 -= RIGHT;
            box.y1 += TOP;
            box.y2 -= BOTTOM;
            if (view.vertical)
                fitWide(box, view.monitor.width / view.monitor.height);
            return box;
        });
    }

    // ---- the row of apps, and room for the bar ----------------------------

    update() {
        this._showDash(this.options.get('stockgs-keep-dash'));
        // GNOME leaves room for a bar at the top by itself, but not for one at another edge.
        const view = this.bar.views.find(v => v.screen.index === this.screen);
        // As a style: GNOME sets an actor's margins from its style each time that changes.
        const {width, height} = view?.geometry.strip ?? {};
        const room = {BOTTOM: height, LEFT: width, RIGHT: width}[view?.edge];
        this._left = view?.edge === 'LEFT' ? width : 0;
        this._beside = Boolean(view?.vertical);
        this._controls.style = room
            ? `${this._style ?? ''} margin-${view.edge.toLowerCase()}: ${room / view.scale}px;` : this._style;
        this._controls.layout_manager._updateWorkAreaBox();
    }

    // GNOME's row of apps stays out of sight, and stands still while it does: it would otherwise build icons for
    // every app that starts, and trip over the ones that were never drawn.
    _showDash(show) {
        const {dash} = this._controls;
        dash.visible = show;
        dash.set_height(show ? -1 : 0);
        if (!show) {
            dash._queueRedisplay = dash._adjustIconSize = () => {};
        } else if (Object.hasOwn(dash, '_queueRedisplay')) {
            delete dash._queueRedisplay;
            delete dash._adjustIconSize;
            for (const {child} of dash._box.get_children()) {
                const icon = child?._delegate?.icon;
                if (icon && !icon.icon)
                    icon._createIconTexture(dash.iconSize);
            }
            dash._queueRedisplay();
        }
    }

    // ---- login ------------------------------------------------------------

    _setStart() {
        const {options, scope} = this;
        if (options.get('hide-overview-on-startup'))
            startOnDesktop(scope, options.settings, CHANGED_KEY);
        else
            giveBackStart(options.settings, CHANGED_KEY);
    }

    // ---- all windows of one app -------------------------------------------

    /** Shows only `app`'s windows in the overview, spread out, on the screen of the bar that was clicked. */
    spread(app, windows, view = null) {
        this._only = Main.overview.visible && this._only?.app === app ? null : {app, windows: new Set(windows)};
        if (!this._only) {
            Main.overview.hide();
            return;
        }
        if (Main.overview.visible) {
            Main.overview.connectObject('hidden', () => {
                Main.overview.disconnectObject(this);
                this._only = {app, windows: new Set(windows)};
                this.showOn(view);
                Main.overview.show();
            }, this);
            Main.overview.hide();
            return;
        }
        this.showOn(view);
        Main.overview.show();
    }

    _isolate() {
        const overview = this;
        this._inject.overrideMethod(Workspace.prototype, '_isOverviewWindow', original => function (window) {
            const {_only} = overview;
            return original.call(this, window) && (!_only || _only.windows.has(window));
        });
        // All of them together, also the ones from other workspaces.
        this._inject.overrideMethod(Workspace.prototype, '_isMyWindow', original => function (window) {
            if (!overview._only?.windows.has(window) || !this.metaWorkspace)
                return original.call(this, window);
            return this.metaWorkspace.active && window.get_monitor() === this.monitorIndex;
        });
        this.scope.add(() => Main.overview.disconnectObject(this));
    }

    // ---- small habits -----------------------------------------------------

    /** Escape in the app grid opened from the bar goes back to the desktop, not to the windows first. */
    _setEscape() {
        const controller = Main.overview._overview._controls._searchController;
        if (!controller)
            return;
        const {options} = this;
        this.scope.connect(global.stage, 'captured-event', (_s, event) => {
            if (event.type() !== Clutter.EventType.KEY_PRESS || event.get_key_symbol() !== Clutter.KEY_Escape ||
                !options.get('show-apps-override-escape') || !Main.overview.visible || Main.modalCount > 1 ||
                !Main.overview.dash.showAppsButton.checked || controller.searchActive)
                return Clutter.EVENT_PROPAGATE;
            Main.overview.hide();
            return Clutter.EVENT_STOP;
        });
    }

    _setClickToExit() {
        const target = Main.layoutManager.overviewGroup;
        const want = this.options.get('overview-click-to-exit');
        if (want && !this._click) {
            this._click = new Clutter.ClickGesture({required_button: Clutter.BUTTON_PRIMARY});
            this._click.connect('recognize', () => {
                const {x, y} = this._click.get_coords_abs();
                const under = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
                // Only the empty parts: windows, apps and the search box take their own clicks.
                if (under === target || under === this._controls || under?.get_parent() === this._controls ||
                    under?.constructor.name?.startsWith('Workspace'))
                    Main.overview.hide();
            });
            target.add_action(this._click);
        } else if (!want && this._click) {
            target.remove_action(this._click);
            this._click = null;
        }
    }

    // ---- hot corner -------------------------------------------------------

    /** With the bar at the bottom the hot corner goes down with it, unless GNOME's own place is wanted. */
    moveHotCorners() {
        const {layoutManager} = Main;
        layoutManager.hotCorners.forEach((corner, index) => {
            const view = this.bar.views.find(v => v.screen.index === index);
            if (!corner || corner.everbar || !view || view.edge !== 'BOTTOM' || this.options.get('stockgs-force-hotcorner'))
                return;
            const {_monitor: monitor, _x: x} = corner;
            corner.destroy();
            const own = new Layout.HotCorner(layoutManager, monitor, x, monitor.y + monitor.height);
            own.everbar = true;
            const rtl = Clutter.get_default_text_direction() === Clutter.TextDirection.RTL;
            own.setBarrierSize = size => {
                // The same two barriers GNOME builds, for a corner whose bar is above it.
                const {prototype} = Layout.HotCorner;
                prototype.setBarrierSize.call(own, 0);
                if (!size)
                    return;
                own._verticalBarrier = new Meta.Barrier({
                    backend: global.backend, x1: x, x2: x, y1: own._y - size, y2: own._y,
                    directions: rtl ? Meta.BarrierDirection.NEGATIVE_X : Meta.BarrierDirection.POSITIVE_X,
                });
                own._horizontalBarrier = new Meta.Barrier({
                    backend: global.backend, x1: rtl ? x - size : x, x2: rtl ? x : x + size, y1: own._y, y2: own._y,
                    directions: Meta.BarrierDirection.NEGATIVE_Y,
                });
                own._pressureBarrier.addBarrier(own._verticalBarrier);
                own._pressureBarrier.addBarrier(own._horizontalBarrier);
            };
            own.setBarrierSize(Math.min(32 * view.scale, view.geometry.strip.height));
            layoutManager.hotCorners[index] = own;
        });
    }

    destroy() {
        this.showOn(null);
        this._inject.clear();
        if (this._click)
            Main.layoutManager.overviewGroup.remove_action(this._click);
        this.scope.dispose();
        // Turned off by the person, not by the lock screen: GNOME's own way of starting comes back.
        if (!Main.sessionMode.isLocked)
            giveBackStart(this.options.settings, CHANGED_KEY);
        this._showDash(true);
        this._controls.style = this._style;
    }
}
