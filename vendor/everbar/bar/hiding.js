// SPDX-License-Identifier: GPL-2.0-or-later
// Hides the bar until it is needed.
//
// The bar slides out over its own edge, cut off there, so it never shows on a screen next to it. Whoever needs
// the bar to stay takes a hold: revealAndHold(bit) and release(bit) (Spawn does, with bit 1).
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Layout from 'resource:///org/gnome/shell/ui/layout.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {gnomeSettings} from '../shared/settings.js';
import {contains, isVertical} from './layout.js';

export const Hold = {NONE: 0, TEMPORARY: 1, PERMANENT: 2, NOTIFY: 4};
const KEYS = [
    'intellihide', 'intellihide-hide-from-windows', 'intellihide-hide-from-monitor-windows', 'intellihide-behaviour',
    'intellihide-use-pointer', 'intellihide-use-pressure', 'intellihide-pressure-threshold',
    'intellihide-pressure-time', 'intellihide-only-secondary', 'intellihide-show-in-fullscreen',
];
const NOTIFY_MS = 5000;
const PUSH_MS = 400;
// This file is loaded once, while GNOME Shell starts.
const LOGIN_US = 15_000_000, loaded = GLib.get_monotonic_time();

export class Hiding {
    constructor(view) {
        this.view = view;
        this.options = view.options;
        this.scope = new Scope();
        this.enabled = false;
        this._holdStatus = Hold.NONE;
        this._shown = true;
        this._pointer = false;          // the pointer asked for the bar, or is on it
        this._run = null;               // what lives only while hiding is on
        this.options.watch(this.scope, KEYS, this.scope.beforeRedraw(() => this.configure()));
    }

    configure() {
        const o = this.options;
        const want = o.get('intellihide') && !(this.view.isPrimary && o.get('intellihide-only-secondary'));
        if (this.enabled)
            this._disable();
        if (want)
            this._enable();
        this.view.bar.placed();
    }

    _enable() {
        const {view, options: o} = this;
        const run = this._run = new Scope();
        const starting = !this._started && GLib.get_monotonic_time() - loaded < LOGIN_US;
        this._started = true;
        this.enabled = true;
        this._track(false);
        this._slide = new St.Adjustment({actor: view.panelBox, lower: 0, upper: 1, value: 0});
        run.connect(this._slide, 'notify::value', () => this._place(this._slide.value));
        run.connect(Main.overview, 'showing', () => this.check(), 'hiding', () => this.check());
        run.connect(global.display, 'in-fullscreen-changed', () => {
            this._setRedirect(this._shown);
            this.check();
        });
        const follow = source => run.connect(source, 'notification-added', (_s, n) => this._onNotification(n));
        run.connect(Main.messageTray, 'source-added', (_t, source) => follow(source),
            'source-removed', (_t, source) => run.release(source));
        Main.messageTray.getSources().forEach(follow);

        if (o.get('intellihide-hide-from-windows') || o.get('intellihide-hide-from-monitor-windows')) {
            const watch = view.bar.windows.watch({
                monitor: view.screen.index, rect: () => (o.get('intellihide-hide-from-monitor-windows') ? view.monitor : view.rect),
                mode: o.get('intellihide-behaviour'), changed: () => this.check(),
            });
            this._watch = watch;
            run.add(() => {
                watch.stop();
                this._watch = null;
            });
        }
        if (o.get('intellihide-use-pointer'))
            this._followPointer(run);
        if (o.get('intellihide-persisted-state') === Hold.PERMANENT)
            this._holdStatus |= Hold.PERMANENT;
        // At login the bar stays a moment, so it is clear that there is one.
        if (starting) {
            this._waiting = true;
            run.timeout(o.get('intellihide-enable-start-delay'), () => {
                this._waiting = false;
                this.check();
            });
        }
        this.check(true);
    }

    _disable() {
        this._setBarrier(false);
        this._pushed = null;
        this._run.dispose();
        this._run = null;
        this.enabled = false;
        this._waiting = false;
        this._pointer = false;
        this._shown = true;
        this._slide.remove_transition('value');
        this._slide = null;
        this._place(0);
        this._setRedirect(false);
        this._track(true);
    }

    // A bar that hides doesn't keep windows off its edge, and decides about fullscreen itself.
    _track(normal) {
        const {panelBox} = this.view;
        const {layoutManager} = Main;
        layoutManager.untrackChrome(panelBox);
        layoutManager.trackChrome(panelBox, {affectsStruts: normal, trackFullscreen: normal});
        if (!normal)
            panelBox.visible = true;
    }

    // ---- when to show -----------------------------------------------------

    get _menuOpen() {
        const {view} = this;
        const active = view.panel.menuManager.activeMenu;
        return this._menu?.isOpen || active?.isOpen || view.bar.previews.isOpenOn(view) ||
            view.taskbar.buttons.some(b => b._menu?.isOpen) || Boolean(view.taskbar._dragged);
    }

    // Whether pushing at the edge can bring the bar out now. A window being dragged, a game that fills the screen, an
    // open menu: no bar, and nothing in the way. Only a file that is being dragged may want to come to the bar.
    _answersPush(state) {
        return Main.actionMode === Shell.ActionMode.NORMAL &&
            (!(state & Clutter.ModifierType.BUTTON1_MASK) || this.view.bar.fileDrag.active) &&
            (!this.view.monitor.inFullscreen || this.options.get('intellihide-show-in-fullscreen'));
    }

    get _wanted() {
        const o = this.options;
        if (this._waiting || this._holdStatus || this._menuOpen)
            return true;
        if (Main.overview.visibleTarget)
            return true;
        if (this.view.monitor.inFullscreen && !o.get('intellihide-show-in-fullscreen'))
            return false;
        if (this._pointer)
            return true;
        return Boolean(this._watch) && !this._watch.near;
    }

    /** Looks again. Hiding waits a moment, unless `now`. */
    check(now = false) {
        if (!this.enabled)
            return;
        this._later = this._run.cancel(this._later);
        const want = this._wanted;
        if (want === this._shown && !now)
            return;
        if (want || now)
            this._show(want, now);
        else
            this._later = this._run.timeout(this.options.get('intellihide-close-delay'), () => {
                this._later = 0;
                if (!this._wanted)
                    this._show(false);
            });
    }

    _show(shown, immediate = false) {
        this._shown = shown;
        if (!shown || !this._letGo)
            this._setBarrier(!shown);
        if (shown)
            this._setRedirect(true);
        const target = shown ? 0 : 1;
        this._slide.remove_transition('value');
        const duration = this.options.get('intellihide-animation-time');
        if (immediate || !duration || !St.Settings.get().enable_animations)
            this._slide.value = target;
        else
            this._slide.ease(target, {duration, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    _place(hidden) {
        const {view} = this;
        const box = view.panelBox;
        const {strip} = view.geometry;
        const far = Math.round((isVertical(view.edge) ? strip.width : strip.height) * hidden);
        if (hidden === 1)
            this._setRedirect(false);
        // GNOME's notifications come down below a bar that is out, not over it.
        if (view.screen.index === Main.layoutManager.primaryIndex)
            Main.messageTray.translation_y = view.edge === 'TOP' && this.enabled ? strip.height - far : 0;
        const [dx, dy] = {TOP: [0, -1], BOTTOM: [0, 1], LEFT: [-1, 0], RIGHT: [1, 0]}[view.edge];
        box.translation_x = dx * far;
        box.translation_y = dy * far;
        if (!far) {
            box.remove_clip();
            return;
        }
        box.set_clip(dx < 0 ? far : 0, dy < 0 ? far : 0, strip.width - Math.abs(dx) * far, strip.height - Math.abs(dy) * far);
    }

    // A game or film that fills the screen is shown without GNOME in between; a bar over it needs GNOME back.
    _setRedirect(on) {
        const want = on && this.enabled && this.view.monitor.inFullscreen;
        if (want === Boolean(this._redirected))
            return;
        this._redirected = want;
        if (want)
            global.compositor.disable_unredirect();
        else
            global.compositor.enable_unredirect();
    }

    // ---- the pointer ------------------------------------------------------

    _followPointer(run) {
        const {view, options: o} = this;
        const onEdge = (x, y) => {
            const m = view.monitor;
            if (!contains(m, x, y))
                return false;
            const {rect} = view;
            const along = isVertical(view.edge) ? y >= rect.y && y < rect.y + rect.height : x >= rect.x && x < rect.x + rect.width;
            if (o.get('intellihide-use-pointer-limit-size') && !along)
                return false;
            return {TOP: y < m.y + 1, BOTTOM: y >= m.y + m.height - 1, LEFT: x < m.x + 1, RIGHT: x >= m.x + m.width - 1}[view.edge];
        };
        const onBar = (x, y) => {
            if (!o.get('intellihide-revealed-hover'))
                return onEdge(x, y);
            const {strip} = view.geometry;
            return contains(o.get('intellihide-revealed-hover-limit-size') ? view.rect : strip, x, y);
        };
        const ask = () => {
            wait = run.cancel(wait);
            wait = run.timeout(o.get('intellihide-reveal-delay'), () => {
                wait = 0;
                this._pointer = true;
                this.check();
            });
        };
        let wait = 0;

        const pressure = o.get('intellihide-use-pressure') &&
            (global.backend.capabilities & Meta.BackendCapabilities.BARRIERS) !== 0;
        if (pressure)
            this._pushed = () => this._makeBarrier(onEdge, ask);
        const atLine = (x, y) => Math.abs({
            TOP: y - view.monitor.y, BOTTOM: y - view.monitor.y - view.monitor.height,
            LEFT: x - view.monitor.x, RIGHT: x - view.monitor.x - view.monitor.width,
        }[view.edge]) <= 2;

        run.connect(global.backend.get_cursor_tracker(), 'position-invalidated', () => {
            const [x, y, state] = global.get_pointer();
            // The line must be gone before the pointer gets there, or it stops at a line that does nothing.
            if (!this._shown && pressure && this._barrier && !this._answersPush(state))
                this._setBarrier(false);
            // Something is being dragged to the edge: a window, a selection. Only a file may want to come to the bar.
            if (!this._shown && (state & Clutter.ModifierType.BUTTON1_MASK) && !view.bar.fileDrag.active) {
                wait = run.cancel(wait);
                return;
            }
            if (this._shown) {
                const on = onBar(x, y);
                if (on !== this._pointer) {
                    this._pointer = on;
                    this.check();
                }
            } else if (pressure) {
                if (!this._barrier && this._answersPush(state) && !atLine(x, y))
                    this._setBarrier(true);
            } else {
                if (!onEdge(x, y))
                    wait = run.cancel(wait);
                else if (!wait)
                    ask();
            }
        });
    }

    // The line the pointer has to push against, while the bar is away. After a push it stays until the bar is out and
    // the hand has stopped, then it goes: with another screen behind it the pointer can go on there.
    _setBarrier(on) {
        this._letGo = this._run.cancel(this._letGo);
        this._barrier?.dispose();
        this._barrier = on ? this._pushed?.() ?? null : null;
    }

    /** The bar has another place or size. */
    placed() {
        if (this._barrier && !this._letGo)
            this._setBarrier(true);
    }

    _makeBarrier(onEdge, ask) {
        const run = new Scope();
        const {view, options: o} = this;
        const m = view.monitor;
        const right = m.x + m.width, bottom = m.y + m.height;
        // With a screen behind this edge, the line past it is that screen's already: no push there would count.
        const {monitors} = Main.layoutManager;
        const lastX = monitors.some(n => n.x === right && n.y < bottom && n.y + n.height > m.y) ? right - 1 : right;
        const lastY = monitors.some(n => n.y === bottom && n.x < right && n.x + n.width > m.x) ? bottom - 1 : bottom;
        // As long as the edge, or as the bar where only that part counts.
        const {x, y, width, height} = o.get('intellihide-use-pointer-limit-size') ? view.rect : m;
        const [x1, y1, x2, y2, direction] = {
            TOP: [x, m.y, x + width, m.y, 'POSITIVE_Y'], BOTTOM: [x, lastY, x + width, lastY, 'NEGATIVE_Y'],
            LEFT: [m.x, y, m.x, y + height, 'POSITIVE_X'], RIGHT: [lastX, y, lastX, y + height, 'NEGATIVE_X'],
        }[view.edge];
        const barrier = new Meta.Barrier({backend: global.backend, x1, y1, x2, y2, directions: Meta.BarrierDirection[direction]});
        const pressure = new Layout.PressureBarrier(o.get('intellihide-pressure-threshold'),
            o.get('intellihide-pressure-time'), Shell.ActionMode.ALL);
        pressure.addBarrier(barrier);
        const id = pressure.connect('trigger', () => {
            const [px, py, state] = global.get_pointer();
            const comes = this._answersPush(state);
            this._letGo = this._run.cancel(this._letGo);
            this._letGo = this._run.timeout(comes ? o.get('intellihide-reveal-delay') + PUSH_MS : 0, () => {
                this._letGo = 0;
                this._setBarrier(false);
            });
            if (!comes)
                return;
            const at = {x: Math.max(m.x, Math.min(right - 1, px)), y: Math.max(m.y, Math.min(bottom - 1, py))};
            if (onEdge(at.x, at.y))
                ask();
        });
        run.add(() => {
            pressure.disconnect(id);
            pressure.destroy();
            barrier.destroy();
        });
        return run;
    }

    // ---- what others ask for ----------------------------------------------

    revealAndHold(bit, immediate = false) {
        if (!this.enabled)
            return;
        this._holdStatus |= bit;
        this._later = this._run.cancel(this._later);
        this._show(true, immediate);
    }

    release(bit) {
        this._holdStatus &= ~bit;
        this.check();
    }

    /** The keyboard shortcut: stay, or hide again. */
    toggle() {
        if (!this.enabled)
            return;
        if (this._holdStatus & Hold.PERMANENT)
            this.release(Hold.PERMANENT);
        else
            this.revealAndHold(Hold.PERMANENT);
        const {settings} = this.options;
        if (settings.get_int('intellihide-persisted-state') > -1)
            settings.set_int('intellihide-persisted-state', this._holdStatus & Hold.PERMANENT);
    }

    _onNotification(notification) {
        // "Do not disturb" is meant for the bar too, and "Copied" or "Unpinned" is no news.
        if (!notification.forFeedback && gnomeSettings('org.gnome.desktop.notifications')?.get_boolean('show-banners'))
            this.notified();
    }

    /** Something wants attention: the bar shows itself for a moment, if the person likes that. */
    notified() {
        if (!this.enabled || !this.options.get('intellihide-show-on-notification'))
            return;
        this.revealAndHold(Hold.NOTIFY);
        this._notify = this._run.cancel(this._notify);
        this._notify = this._run.timeout(NOTIFY_MS, () => {
            this._notify = 0;
            this.release(Hold.NOTIFY);
        });
    }

    menuChanged(menu) {
        if (menu !== undefined)
            this._menu = menu;
        this.check();
    }

    destroy() {
        if (this.enabled)
            this._disable();
        this.scope.dispose();
    }
}
