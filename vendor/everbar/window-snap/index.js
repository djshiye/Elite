// SPDX-License-Identifier: GPL-2.0-or-later
// Window snapping: drag a window into a corner of the screen for a quarter of it, or hold a key while dragging to pick
// from zones. GNOME's own halves and maximise stay as they are; the corners show in GNOME's own preview.
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Mtk from 'gi://Mtk';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {CORNERS, cornerAt, isSame, keptIn, nextZone, pulledOut, rectOf, zoneAt, zonesOf} from './zones.js';

const LOOK = 40;                // while a window is dragged, in milliseconds
const REST = 120;               // in a corner before it counts, so passing through one does nothing
const FADE = 120;
const SETTLE = 300;             // for a window to take on the size it was given
const PATIENCE = 3000;          // for one that is busy
const ZONE_KEYS = [Clutter.ModifierType.CONTROL_MASK, Clutter.ModifierType.SHIFT_MASK, 0];

const frameOf = window => {
    const {x, y, width, height} = window.get_frame_rect();
    return {x, y, width, height};
};

/** The zones of one screen, drawn under the window that is dragged. */
class ZonesView {
    constructor(rects, window) {
        this._actor = new St.Widget({opacity: 0});
        this._zones = rects.map(({x, y, width, height}) => {
            const zone = new St.Widget({style_class: 'everbar-zone'});
            zone.set_position(x, y);
            zone.set_size(width, height);
            this._actor.add_child(zone);
            return zone;
        });
        const actor = window.get_compositor_private();
        if (actor)
            global.window_group.insert_child_below(this._actor, actor);
        else
            global.window_group.add_child(this._actor);
        this._actor.ease({opacity: 255, duration: FADE, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    choose(index) {
        this._zones.forEach((zone, i) => zone[i === index ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('chosen'));
    }

    destroy() {
        this._actor.destroy();
    }
}

export class WindowSnap {
    constructor(settings) {
        this._settings = settings;
    }

    enable() {
        this._scope = new Scope();
        // {rect, frame, size} of each window that was snapped: where it was sent, where it ended up (a window may not
        // want to be that small; null until it is known), and how large it was before.
        this._snapped = new WeakMap();
        this._waiting = new Map();      // window → {rect, stop} while it goes back to its own size
        this._drag = null;
        this._scope.connect(global.display,
            'grab-op-begin', (_d, window, op) => this._began(window, op),
            'grab-op-end', (_d, window) => this._ended(window));
        const bind = (key, run) => {
            Main.wm.addKeybinding(key, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL, () => {
                const window = global.display.focus_window;
                if (window && this._canSnap(window))
                    run(window);
            });
            this._scope.add(() => Main.wm.removeKeybinding(key));
        };
        for (const [corner, zone] of Object.entries(CORNERS))
            bind(`snap-${corner}`, window => this._snap(window, rectOf(zone, this._areaOf(window.get_monitor()), this._gap)));
        bind('snap-next', window => this._step(window, 1));
        bind('snap-previous', window => this._step(window, -1));
        this._scope.add(() => this._endDrag());
        this._scope.add(() => this._waiting.forEach(({stop}) => stop()));
    }

    disable() {
        this._scope.dispose();
        this._snapped = null;
    }

    get _gap() {
        return this._settings.get_int('gap') * St.ThemeContext.get_for_stage(global.stage).scale_factor;
    }

    _areaOf(monitor) {
        return Main.layoutManager.getWorkAreaForMonitor(monitor);
    }

    _canSnap(window) {
        // A window at full or half size says that it can't be moved, but it can once it is at its own size.
        const isMovable = window.get_maximize_flags() ? window.can_maximize() : window.allows_move() && window.allows_resize();
        return isMovable && window.get_window_type() === Meta.WindowType.NORMAL && !window.is_fullscreen() && window.get_monitor() >= 0;
    }

    // ---- dragging ----------------------------------------------------------

    _began(window, op) {
        // Beside the kind of movement, the number says how it was started.
        const {MOVING, MOVING_UNCONSTRAINED} = Meta.GrabOp;
        if (!window || ![MOVING, MOVING_UNCONSTRAINED].includes(op) || !this._canSnap(window))
            return;
        this._endDrag();
        const known = this._whereSnapped(window);
        if (known)
            known.frame = frameOf(window);
        this._drag = {
            window, target: null, corner: '', since: 0, zones: null,
            // Pulled out of a zone, it gets its old size back.
            wasSnapped: known,
        };
        this._drag.timer = this._scope.timeout(LOOK, () => {
            this._look();
            return true;
        });
    }

    _look() {
        const drag = this._drag;
        const [x, y, state] = global.get_pointer();
        const index = Main.layoutManager.monitors.findIndex(m =>
            x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height);
        const monitor = Main.layoutManager.monitors[index];
        if (!monitor)
            return;
        const key = ZONE_KEYS[this._settings.get_int('zone-key')];
        const wantsZones = this._settings.get_boolean('zones') && (key ? (state & key) !== 0 : true);
        if (wantsZones) {
            this._lookAtZones(drag, index, x, y);
            return;
        }
        this._hideZones(drag);
        const corner = this._settings.get_boolean('corners') ? cornerAt(monitor, x, y) : null;
        const name = corner ? `${corner}/${index}` : '';
        if (name !== drag.corner) {
            if (drag.corner && drag.target)
                Main.wm._tilePreview?.close();
            Object.assign(drag, {corner: name, since: Date.now(), target: null});
        }
        if (!corner || Date.now() - drag.since < REST)
            return;
        drag.target = rectOf(CORNERS[corner], this._areaOf(index), this._gap);
        // Again each time: GNOME shows and hides its own halves in the meantime.
        Main.wm._showTilePreview(null, drag.window, new Mtk.Rectangle(drag.target), index);
    }

    _lookAtZones(drag, index, x, y) {
        Main.wm._tilePreview?.close();
        drag.corner = '';
        const area = this._areaOf(index);
        const zones = zonesOf(this._settings.get_string('layout'), area);
        if (drag.zones?.index !== index) {
            this._hideZones(drag);
            const rects = zones.map(zone => rectOf(zone, area, this._gap));
            drag.zones = {index, rects, view: new ZonesView(rects, drag.window)};
        }
        const chosen = zoneAt(zones, area, x, y);
        drag.zones.view.choose(chosen);
        drag.target = drag.zones.rects[chosen] ?? null;
    }

    _hideZones(drag) {
        if (!drag.zones)
            return;
        drag.zones.view.destroy();
        drag.zones = drag.target = null;
    }

    _ended(window) {
        const drag = this._drag;
        if (!drag || drag.window !== window)
            return;
        const [x, y, state] = global.get_pointer();
        // With Escape the button is still down, and the window goes back to where it was.
        const isCancelled = (state & Clutter.ModifierType.BUTTON1_MASK) !== 0;
        const {target, wasSnapped} = drag;
        this._endDrag();
        if (isCancelled)
            return;
        // After GNOME is done with it: it may have made it half a screen.
        this._scope.timeout(0, () => {
            if (!window.get_compositor_private())
                return;
            if (target)
                this._snap(window, target, wasSnapped?.size);
            else if (wasSnapped && window.get_maximize_flags() === 0 && !isSame(wasSnapped.frame, frameOf(window), 2))
                this._pullOut(window, wasSnapped, x, y);
        });
    }

    _endDrag() {
        const drag = this._drag;
        if (!drag)
            return;
        this._drag = null;
        this._scope.cancel(drag.timer);
        if (drag.corner && drag.target)
            Main.wm._tilePreview?.close();
        this._hideZones(drag);
    }

    // ---- moving ------------------------------------------------------------

    /** What is known of a window that is still where it was snapped to, or null. */
    _whereSnapped(window) {
        const known = this._snapped.get(window);
        if (!known || window.get_maximize_flags())
            return null;
        const now = frameOf(window);
        return !known.frame || [known.frame, known.rect].some(rect => isSame(rect, now, 2)) ? known : null;
    }

    _snap(window, rect, size = null) {
        this._waiting.get(window)?.stop();
        if (!window.get_maximize_flags()) {
            this._send(window, rect, size);
            return;
        }
        // GNOME may have only just asked it to fill the height, and then it is at its own size still.
        if (size || frameOf(window).height < this._areaOf(window.get_monitor()).height - 2) {
            window.unmaximize();
            this._send(window, rect, size);
            return;
        }
        // Its own size is only known once the window has gone back to it.
        const ids = [];
        const stop = () => {
            this._waiting.delete(window);
            ids.forEach(id => window.disconnect(id));
            this._scope.cancel(timer);
        };
        const go = () => {
            stop();
            this._send(window, rect, size);
        };
        // It never answered, so its own size isn't known and there is nothing to give back.
        const timer = this._scope.timeout(PATIENCE, () => {
            stop();
            this._snapped.delete(window);
            window.move_resize_frame(true, rect.x, rect.y, rect.width, rect.height);
        });
        ids.push(window.connect('size-changed', () => {
            if (!window.get_maximize_flags())
                go();
        }), window.connect('unmanaging', stop));
        this._waiting.set(window, {rect, stop});
        window.unmaximize();
    }

    _send(window, rect, size) {
        const last = this._whereSnapped(window);
        const {width, height} = size ?? last?.size ?? frameOf(window);
        const known = {rect, frame: null, size: {width, height}};
        this._snapped.set(window, known);
        const area = this._areaOf(global.display.get_monitor_index_for_rect(new Mtk.Rectangle(rect)));
        const place = () => {
            const now = frameOf(window);
            const {x, y} = keptIn({...now, x: rect.x, y: rect.y}, area);
            if (x !== now.x || y !== now.y)
                window.move_frame(true, x, y);
            return {...now, x, y};
        };
        // GNOME leaves a window where it is when that can't be made as small as it is asked to be.
        const isLarge = last?.frame && !isSame(last.frame, last.rect, 2);
        if (isLarge)
            place();
        const before = frameOf(window);
        let looks = isLarge ? 1 : PATIENCE / SETTLE;
        window.move_resize_frame(true, rect.x, rect.y, rect.width, rect.height);
        this._scope.timeout(SETTLE, () => {
            if (this._snapped.get(window) !== known || known.frame || !window.get_compositor_private() || window.get_maximize_flags())
                return false;
            // Still as before: it may be busy.
            const now = frameOf(window);
            if (isSame(before, now) && !isSame(rect, now, 2) && --looks > 0)
                return true;
            known.frame = place();
            return false;
        });
    }

    _pullOut(window, known, x, y) {
        this._snapped.delete(window);
        const rect = pulledOut(frameOf(window), known.size, x, y, this._areaOf(window.get_monitor()));
        window.move_resize_frame(true, rect.x, rect.y, rect.width, rect.height);
    }

    _step(window, step) {
        const area = this._areaOf(window.get_monitor());
        const rects = zonesOf(this._settings.get_string('layout'), area).map(zone => rectOf(zone, area, this._gap));
        this._snap(window, rects[nextZone(rects, (this._waiting.get(window) ?? this._whereSnapped(window))?.rect ?? frameOf(window), step)]);
    }
}
