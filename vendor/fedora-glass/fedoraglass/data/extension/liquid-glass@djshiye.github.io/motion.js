// Motion: a light that follows the pointer, and press and open springs.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';

import {getFrost, liquidNow, moving} from './glass.js';
import {followers} from './common.js';
import {springStep as spring} from './curves.js';
import {report} from './safety.js';

// ---- motion: a light that follows the pointer, press and open springs --------------
// Nothing runs while the pointer is still: a pointer event schedules one step
// before the next redraw, and steps go on only while a spring is still moving.
const PRESS_SCALE = 0.985;  // a pressed button or menu item, at the bottom of its give
// What gives under a press: panel buttons, Dash to Panel app icons, menu items, toggles.
const PRESSABLE = ['panel-button', 'overview-tile', 'show-apps', 'popup-menu-item', 'arcmenu-menu-item',
    'quick-toggle', 'quick-menu-toggle', 'icon-button', 'button'];
const REACH = 220;          // px around a pane where the pointer lights its rim

// A press's light (look.pressLight, opt-in), after the press glow of Liquid Glass UI
// (github.com/bilalgursen/liquid-glass, MIT): light let into the glass where the press
// landed (glass.js). It comes up fast, stays while held and at least `hold` s, then
// fades as it spreads. Its reach is measured in heights of what was pressed: a wide
// control lights a wide area, a taskbar icon (about as wide as tall: `small`) a tight
// one, and a choice in an open menu (`select`) a softer, wider glow of its own size.
// Rise, fade and spread are critically damped springs (omega, 1/s). While the press is
// held it opens up only to `held` of its spread, quickly (`heldRate`), and then rests:
// a held press draws nothing after about 0.7 s. Let go, it spreads the rest as it fades.
const GLOW = {amount: 3.55, stack: 3, hold: 0.2, rise: 60, fade: 5.5, spread: 5, held: 0.45, heldRate: 16,
    reach: 1.65, wider: 3, select: 0.45, selectReach: 1.6, selectWider: 1.2};
const GLOW_SMALL = {reach: 0.7, wider: 0.7, rise: 24};
// A choice in an open menu (GLOW.select), not a button.
const CHOICES = ['popup-menu-item', 'arcmenu-menu-item', 'quick-toggle', 'quick-menu-toggle'];
// A menu melting out of the panel (grow.melt, follower.js): its bridge holds until the menu
// is `detach` of the way open, then thins (falls by e per 1/snap s) and lets go, after the
// gooey popup of Liquid Glass UI (MIT). Once it has let go (follower.js neckBreak), what is
// left pulls back `pull` times as fast: a bump of a px or two that would otherwise keep the
// menu redrawing for most of a second after the neck is gone. The menu grows to its size in
// about 0.08 s: the bridge holds until then, so it is seen at the menu's full size. A wide
// bridge (a wide button) thins faster, so that every one lets go within `thin` s, and what
// is left is gone about when the menu's own spring settles: it costs no frames of its own.
const NECK = {detach: 0.9, snap: 4, thin: 0.25, pull: 8};
// GNOME 51: the click gesture a menu manager puts on the open menu, which closes it on a
// press outside it (js/ui/popupMenu.js, PopupMenuManager).
const MENU_CLOSER = 'popup-manager-click-gesture';

// GNOME 51's "Reduce Motion" (Accessibility) is a setting of its own, next to the older
// "animations off". GNOME's own window animations become plain fades with it; up to 1.7.8
// Fedora Glass still played its genie, bounce and springs. GNOME 50 has no such setting.
function reducedMotion(settings) {
    return St.ReducedMotion !== undefined && settings.reduced_motion === St.ReducedMotion.REDUCE;
}

// Follows both settings; returns the handler ids to disconnect.
function watchMotion(settings, fn) {
    const ids = [settings.connect('notify::enable-animations', fn)];
    if (St.ReducedMotion !== undefined)
        ids.push(settings.connect('notify::reduced-motion', fn));
    return ids;
}

export class Motion {
    constructor() {
        this._state = new Map();    // follower -> springs
        this._pointer = null;
        this._later = 0;
        this._last = 0;
        this._settings = St.Settings.get();
        const on = () => Boolean(this._settings.enable_animations) && !reducedMotion(this._settings);
        this._animate = on();
        // Reduce animation can change at any time: follow it at once, pointer still or not.
        this._animIds = watchMotion(this._settings, () => {
            this._animate = on();
            this._kick();
        });
        // The cursor tracker reports every pointer move, also ones the stage's
        // event chain never sees: up to a thousand a second from a gaming mouse. So this
        // only notes that the pointer moved; where to is asked once, in the step before
        // the next frame (up to 1.7.7 every move asked GNOME for the pointer and went
        // through all the glass).
        this._pointerMoved = true;
        this._cursor = global.backend.get_cursor_tracker();
        this._cursorId = this._cursor.connect('position-invalidated', () => {
            this._pointerMoved = true;
            // Nothing on screen the pointer can light (no glass shown, or pointer light
            // off) and nothing still settling: skip the step, and the frame it asks for.
            if (!this._later && (this._last || this._lightable()))
                this._kick();
        });
        this._stage = global.stage.connect('captured-event', (_s, event) => {
            this.event(event);
            return Clutter.EVENT_PROPAGATE;
        });
        // An open menu holds a grab, so presses go to it and not to the stage: the menu's
        // own captured-event tells of them (follower.js). A press outside it closes it.
        // GNOME 50's menu manager lets the menu's captured-event have that press too, but
        // GNOME 51's takes it first, with a click gesture on the menu, and no actor sees it:
        // that gesture tells of the press instead (_hookCloser), so it lights the glass.
        this._closer = null;
        this._closerLater = 0;
        this._grabId = global.stage.connect('notify::is-grabbed', () => this._hookCloser());
    }

    // The gesture goes on the menu just after its grab starts: look once GNOME is done.
    // It stays hooked when the grab ends (the manager's other menus use the same one), until
    // another manager's (ArcMenu's, say) replaces it or the glass stops: one at most.
    // Only for the press light (opt-in): with it off nothing is hooked, and a press that
    // closes a menu goes unheard on GNOME 51 as it always did (no light to show for it).
    _hookCloser() {
        if (this._closerLater || !global.stage.is_grabbed)
            return;
        if (!this._pressLit()) {
            this._dropCloser();
            return;
        }
        this._closerLater = global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
            this._closerLater = 0;
            const g = global.stage.get_grab_actor?.()?.get_action?.(MENU_CLOSER) ?? null;
            if (g && g !== this._closer?.g) {
                this._dropCloser();
                // Asked after the manager, which says yes only to a press outside the menu
                // (no further handler runs on its no). The press is read here: once the
                // gesture recognizes, the manager has closed the menu, which empties it.
                // An error of ours must never keep the menu open: always yes, from us.
                const id = g.connect('may-recognize', () => {
                    try {
                        const event = g.get_point_event(0);
                        if (event)
                            this.event(event);
                    } catch (e) {
                        report('a press that closes a menu', e);
                    }
                    return true;
                });
                this._closer = {g, id};
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    _dropCloser() {
        if (this._closer)
            this._closer.g.disconnect(this._closer.id);
        this._closer = null;
    }

    // Whether any glass lets in the light of a press (look.pressLight, opt-in).
    _pressLit() {
        if (!this._animate)
            return false;
        for (const f of followers) {
            if ((this._look(f).pressLight ?? 0) > 0)
                return true;
        }
        return false;
    }

    /** Where the pointer is, asked only when it moved since the last time. */
    _where() {
        if (this._pointerMoved || !this._pointer) {
            this._pointerMoved = false;
            const [x, y] = global.get_pointer();
            this._pointer = [x, y];
        }
        return this._pointer;
    }

    /**
     * Whether a step would change nothing: the pointer out of reach of all the glass,
     * no light on, nothing pressed, opening or settling. (px, py): the pointer.
     */
    _atRest(px, py) {
        if (this._item)
            return false;
        for (const f of followers) {
            const st = this._state.get(f);
            if (st && (st.k !== 0 || st.press !== 0 || st.pressV !== 0 || st.pressT !== 0 || st.glow !== 0 || st.level !== 0 ||
                       (st.neck ?? 0) !== 0))
                return false;
            const r = f.rect;
            if (!r)
                continue;
            if (st && (st.open !== 1 || st.openV !== 0 || (st.pullX ?? 0) !== 0 || (st.pullY ?? 0) !== 0))
                return false;
            if (this._animate && (this._look(f).pointerLight ?? 0) > 0) {
                const dx = Math.max(r[0] - px, 0, px - r[0] - r[2]);
                const dy = Math.max(r[1] - py, 0, py - r[1] - r[3]);
                if (dx < REACH && dy < REACH)
                    return false;   // near enough to light it (or nearly: the step decides)
            }
        }
        return true;
    }

    _look(f) {
        return f.settings?.look ?? {};
    }

    _st(f) {
        let st = this._state.get(f);
        if (!st) {
            st = {x: null, y: null, k: 0, press: 0, pressV: 0, pressT: 0, open: 1, openV: 0,
                glow: 0, glowV: 0, spread: 0, spreadV: 0, hold: 0, level: 0, gx: 0, gy: 0, gh: 0, tune: null, neck: 0};
            this._state.set(f, st);
        }
        return st;
    }

    event(event) {
        const type = event.type();
        if (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN) {
            // GNOME 50 events carry no source: ask the stage which actor got it.
            const source = global.stage.get_event_actor(event);
            this._pressItem(source);
            const [x, y] = event.get_coords();
            for (const f of followers) {
                const r = f.rect;
                if (r && this._look(f).motion > 0 && x >= r[0] && y >= r[1] && x < r[0] + r[2] && y < r[1] + r[3]) {
                    this._st(f).pressT = 1;
                    if (this._animate && (this._look(f).pressLight ?? 0) > 0)
                        this._lightUp(f, x, y, source);
                }
            }
            this._watchRelease(type === Clutter.EventType.TOUCH_BEGIN);
            this._kick();
        } else if (type === Clutter.EventType.BUTTON_RELEASE || type === Clutter.EventType.TOUCH_END ||
                   type === Clutter.EventType.TOUCH_CANCEL) {
            this._released();
        }
    }

    /**
     * A press at (x, y) on f's glass lets light in there (look.pressLight). Presses that
     * land while the last one still glows add up, to GLOW.stack at most. How far it
     * reaches goes by what was pressed: the button or menu item under it, else the glass.
     */
    _lightUp(f, x, y, source) {
        const st = this._st(f);
        const r = f.rect;
        let a = source;
        while (a && !(a.reactive && PRESSABLE.some(c => a.has_style_class_name?.(c))))
            a = a.get_parent();
        if (a && !f.target?.contains?.(a))
            a = null;
        let [w, h] = a ? a.get_transformed_size() : [r[2], r[3]];
        if (!(w > 1 && h > 1))
            [w, h] = [r[2], r[3]];
        h = Math.min(h, r[3]);
        const choice = !!a && CHOICES.some(c => a.has_style_class_name?.(c));
        // About as wide as tall (an icon): a tight light. From 2.4 times as wide: the full one.
        const t = Math.max(0, Math.min(1, (w / Math.max(h, 1) - 2) / 0.4));
        const small = choice ? 0 : 1 - t * t * (3 - 2 * t);
        const mix = (p, q) => p + (q - p) * small;
        st.tune = choice ? {rise: GLOW.rise, reach: GLOW.selectReach, wider: GLOW.selectWider}
            : {rise: mix(GLOW.rise, GLOW_SMALL.rise), reach: mix(GLOW.reach, GLOW_SMALL.reach),
                wider: mix(GLOW.wider, GLOW_SMALL.wider)};
        st.level = Math.min(Math.max(st.glow, 0) + (choice ? GLOW.select : 1), GLOW.stack);
        st.hold = GLOW.hold;
        [st.gx, st.gy, st.gh] = [x, y, h];
    }

    // A press's light, one step: true while it still changes.
    _stepLight(st, dt) {
        if (st.level === 0 && st.glow === 0)
            return false;
        const lit = st.pressT > 0 || st.hold > 0;
        st.hold = Math.max(0, st.hold - dt);
        const T = st.tune ?? {rise: GLOW.rise};
        const om = lit ? T.rise : GLOW.fade;
        const to = lit ? st.level : 0;
        // Held, it opens up to `held` of its spread and no further back (a press landing on a
        // light that is still spreading out keeps its size); let go, the rest as it fades.
        const wide = lit ? Math.max(GLOW.held, Math.min(st.spread, 1)) : st.glow > 0.004 ? 1 : 0;
        const os = lit ? GLOW.heldRate : GLOW.spread;
        [st.glow, st.glowV] = spring(st.glow, st.glowV, to, om * om, 2 * om, dt);
        [st.spread, st.spreadV] = spring(st.spread, st.spreadV, wide, os * os, 2 * os, dt);
        if (!lit && st.glow < 0.004 && Math.abs(st.glowV) < 0.05) {
            [st.glow, st.glowV, st.spread, st.spreadV, st.level] = [0, 0, 0, 0, 0];
            return true;    // this last step puts the light out
        }
        // Held at its full strength and spread: nothing changes (and nothing is redrawn)
        // until the press ends, which steps again; a hold still running out keeps stepping.
        if (lit && Math.abs(st.glow - to) + Math.abs(st.glowV) < 1e-3 &&
            Math.abs(st.spread - wide) + Math.abs(st.spreadV) < 2e-3) {     // 2e-3: a third of a px
            [st.glow, st.glowV, st.spread, st.spreadV] = [to, 0, wide, 0];
            return st.hold > 0;
        }
        return true;
    }

    // What the shader gets of a press's light (glass.js glow, glow_x, glow_y, glow_r).
    _lightOf(st) {
        if (!(st.glow > 0))
            return {glow: 0};
        const T = st.tune ?? {reach: GLOW.reach, wider: GLOW.wider};
        const far = Math.max(0, Math.min(1, st.spread));
        return {glow: Math.max(0, st.glow) * GLOW.amount, gx: st.gx, gy: st.gy, gr: st.gh * (T.reach + T.wider * far)};
    }

    // A menu or drag grab can swallow the release: while anything is pressed, look
    // at the buttons themselves, so nothing stays pressed. A touch has no button
    // state to look at; it lets go after 600 ms at most.
    _watchRelease(touch) {
        if (this._relId)
            GLib.source_remove(this._relId);
        const t0 = GLib.get_monotonic_time();
        const held = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
            Clutter.ModifierType.BUTTON3_MASK;
        this._relId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 50, () => {
            const up = touch ? GLib.get_monotonic_time() - t0 > 600000 : !(global.get_pointer()[2] & held);
            if (!up)
                return GLib.SOURCE_CONTINUE;
            this._relId = 0;
            this._released();
            return GLib.SOURCE_REMOVE;
        });
    }

    _released() {
        if (this._relId)
            GLib.source_remove(this._relId);
        this._relId = 0;
        for (const st of this._state.values())
            st.pressT = 0;
        if (this._item)
            this._item.to = 1;
        this._kick();
    }

    // The button or menu item under a press gives a little, like the glass under it.
    _pressItem(source) {
        if (!this._animate)
            return;
        let a = source;
        while (a && !(a.reactive && PRESSABLE.some(c => a.has_style_class_name?.(c))))
            a = a.get_parent();
        if (!a || !followers.size || ![...followers].some(f => f.anchor.contains(a)))
            return;   // only on glass surfaces
        if (this._item?.actor !== a) {
            this._settleItem();
            const id = a.connect('destroy', () => {
                if (this._item?.actor === a)
                    this._item = null;
            });
            const pivot = a.get_pivot_point();     // put back when it settles
            a.set_pivot_point(0.5, 0.5);
            this._item = {actor: a, id, pivot, s: 1, v: 0, to: 1};
        }
        // Frozen glass gives less (weather frost): the item under the press too.
        this._item.to = 1 - (1 - PRESS_SCALE) * liquidNow(1);
    }

    _settleItem() {
        const it = this._item;
        this._item = null;
        if (!it)
            return;
        try {
            it.actor.set_scale(1, 1);
            it.actor.set_pivot_point(...it.pivot);
            it.actor.disconnect(it.id);
        } catch {}   // already gone
    }

    _stepItem(dt) {
        const it = this._item;
        if (!it)
            return false;
        if (!this._animate) {
            this._settleItem();
            return false;
        }
        [it.s, it.v] = spring(it.s, it.v, it.to, 1370, 44, dt);
        if (it.to === 1 && Math.abs(1 - it.s) + Math.abs(it.v) < 1e-4) {
            this._settleItem();
            return false;
        }
        it.actor.set_scale(it.s, it.s);
        return true;
    }

    opened(f) {
        if (!this._animate || !(this._look(f).motion > 0))
            return;
        const st = this._st(f);
        st.open = 0;          // the bevel condenses from flat, with a little overshoot
        st.openV = 0;
        f.setMotion({open: 0});
        // Growing out of the panel's glass (grow.melt): joined to it at first.
        st.neck = f.melting ? 1 : 0;
        this._kick();
    }

    forget(f) {
        this._state.delete(f);
    }

    _lightable() {
        for (const f of followers) {
            if (f.rect && this._animate && (this._look(f).pointerLight ?? 0) > 0)
                return true;
            // A light still on (left lit when the pane hid) must fade out.
            if ((this._state.get(f)?.k ?? 0) > 0.003)
                return true;
        }
        return false;
    }

    _kick() {
        if (this._later)
            return;
        this._later = global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
            this._later = 0;
            this._step();
            return GLib.SOURCE_REMOVE;
        });
    }

    _step() {
        const [px, py] = this._where();
        // The pointer moves about far from any glass: nothing to work out for any pane.
        if (!this._last && this._atRest(px, py))
            return;
        const now = GLib.get_monotonic_time() / 1e6;
        const dt = Math.min(0.033, Math.max(0.001, this._last ? now - this._last : 0.016));
        this._last = now;
        const animate = this._animate;
        let moving = false;
        for (const f of followers) {
            const r = f.rect;
            if (!r) {
                // Hidden: let go at once, so it never reopens still pressed.
                const st = this._state.get(f);
                if (st) {
                    [st.press, st.pressV, st.pressT] = [0, 0, 0];
                    if (st.glow !== 0 || st.level !== 0) {
                        [st.glow, st.glowV, st.spread, st.spreadV, st.level, st.hold] = [0, 0, 0, 0, 0, 0];
                        f.setMotion({glow: 0});
                    }
                    st.neck = 0;
                    // And its pointer light goes out. A menu closes with the pointer on it
                    // (you clicked an item), and up to 1.7.4 its light then stayed "on" for
                    // good: every pointer move after that woke this controller for nothing,
                    // also with no glass on screen at all, and the menu reopened lit where
                    // the pointer had been.
                    if (st.k > 0) {
                        [st.k, st.x, st.y] = [0, null, null];
                        f.setMotion({k: 0});
                    }
                }
                continue;
            }
            const L = this._look(f);
            const st = this._st(f);
            // The pointer lights the rim nearest to it while it is near the pane.
            const w = animate ? L.pointerLight ?? 0 : 0;
            let tk = 0;
            let [tx, ty] = [st.x, st.y];
            // A press follows the pointer even with the pointer light off (it used to
            // stay at the pane's top left corner then).
            if (w > 0 || st.pressT > 0 || st.press > 0.01) {
                [tx, ty] = [px, py];
                const dx = Math.max(r[0] - tx, 0, tx - r[0] - r[2]);
                const dy = Math.max(r[1] - ty, 0, ty - r[1] - r[3]);
                tk = w > 0 ? Math.min(1, w * 1.6) * Math.max(0, 1 - Math.hypot(dx, dy) / REACH) : 0;
            }
            const held = st.pressT > 0 || st.press > 0.01;
            if (st.x === null || (st.k < 0.01 && !held))
                [st.x, st.y] = [tx, ty];     // a light that is off jumps; a lit one (or a press) glides
            // How liquid the glass is (the app's slider): 1 is the original feel. More
            // liquid, the press point trails the pointer further and springs back with
            // more wobble; less, it follows closely and settles without overshoot.
            // Frozen over (weather frost), the glass is stiff whatever the slider says.
            const lq = liquidNow(Math.max(0.25, Math.min(2.5, L.liquid ?? 1)));
            const e = 1 - Math.exp(-dt / (0.04 * lq ** 0.75));
            const fade = 1 - Math.exp(-dt / 0.08);
            const prev = [st.x, st.y, st.k, st.press, st.open];
            if (tx !== null) {
                st.x += (tx - st.x) * e;
                st.y += (ty - st.y) * e;
            }
            st.k += (tk - st.k) * fade;
            // Press and open: springs with a small overshoot.
            if (animate) {
                [st.press, st.pressV] = spring(st.press, st.pressV, st.pressT, 1370, Math.min(74, 44 / Math.sqrt(lq)), dt);   // ~180 ms
                // Opening, the bevel overshoots a little; frozen, it settles with no bounce.
                [st.open, st.openV] = spring(st.open, st.openV, 1, 900, 36 + 24 * getFrost().flakes, dt);   // ~220 ms
            } else {
                [st.press, st.pressV, st.open, st.openV] = [0, 0, 1, 0];
            }
            // A press's light (look.pressLight): comes up, holds, fades as it spreads.
            const glowWas = st.glow, spreadWas = st.spread;
            let glowing = false;
            if (animate)
                glowing = this._stepLight(st, dt);
            else if (st.glow !== 0 || st.level !== 0)
                [st.glow, st.glowV, st.spread, st.spreadV, st.level, st.hold] = [0, 0, 0, 0, 0, 0];
            const settled = (tx === null || Math.abs(tx - st.x) + Math.abs(ty - st.y) < 0.5) &&
                Math.abs(tk - st.k) < 0.005 &&
                Math.abs(st.pressT - st.press) + Math.abs(st.pressV) < 0.002 &&
                Math.abs(1 - st.open) + Math.abs(st.openV) < 0.002;
            if (settled) {
                [st.x, st.y, st.k, st.press, st.open] = [tx, ty, tk, st.pressT, 1];
                st.pressV = st.openV = 0;
            } else {
                moving = true;
            }
            if (glowing)
                moving = true;
            if (st.glow !== glowWas || st.spread !== spreadWas)
                f.setMotion(this._lightOf(st));
            // A menu melting out of the panel: once it is a little way open its bridge
            // thins and lets go.
            if ((st.neck ?? 0) > 0) {
                const neckWas = st.neck;
                if (!animate)
                    st.neck = 0;
                else if (st.open >= NECK.detach) {
                    const brk = f.neckBreak ?? 0;
                    const rate = brk > 0 ? Math.max(NECK.snap, Math.log(1 / brk) / NECK.thin) : NECK.snap;
                    st.neck *= Math.exp(-rate * (st.neck < brk ? NECK.pull : 1) * dt);
                }
                if (st.neck < 0.01)
                    st.neck = 0;
                if (st.neck !== neckWas)
                    f.setMotion({neck: st.neck});
                if (st.neck > 0)
                    moving = true;
            }
            const now_ = [st.x, st.y, st.k, st.press, st.open];
            // Dragged while pressed, glass more liquid than the original is drawn out
            // towards the pointer (glass.js touch()); at 1 and below it stays round.
            const drawOut = 1.5 * Math.max(0, lq - 1) * (st.press > 0.01 && tx !== null ? 1 : 0);
            const pull = [drawOut * ((tx ?? 0) - st.x), drawOut * ((ty ?? 0) - st.y)];
            const pulled = Math.abs(pull[0] - (st.pullX ?? 0)) + Math.abs(pull[1] - (st.pullY ?? 0)) > 0.25;
            [st.pullX, st.pullY] = pull;
            // Only what shows: an unlit pointer moving about costs nothing.
            const lit = st.k > 0.003 || prev[2] > 0.003 || held;
            // Settling lands exactly on the rest values: a last step too small to
            // pass the thresholds would leave a menu at 0.999 of its size (soft
            // text, and glass a pixel or two off its edge).
            const landed = settled && now_.some((v, i) => i > 1 && v !== prev[i]);
            if (landed || pulled || now_.some((v, i) => (i > 1 || lit) && Math.abs(v - prev[i]) > (i < 2 ? 0.25 : 1e-3)))
                f.setMotion({sx: st.x ?? 0, sy: st.y ?? 0, k: st.k, press: st.press, open: st.open, pullX: st.pullX, pullY: st.pullY});
        }
        if (this._stepItem(dt))
            moving = true;
        if (moving)
            this._kick();
        else
            this._last = 0;
    }

    destroy() {
        if (this._later)
            global.compositor.get_laters().remove(this._later);
        this._later = 0;
        if (this._relId)
            GLib.source_remove(this._relId);
        this._relId = 0;
        global.stage.disconnect(this._stage);
        if (this._closerLater)
            global.compositor.get_laters().remove(this._closerLater);
        this._closerLater = 0;
        global.stage.disconnect(this._grabId);
        this._dropCloser();
        this._cursor.disconnect(this._cursorId);
        for (const id of this._animIds)
            this._settings.disconnect(id);
        this._settleItem();
        for (const f of followers)
            f.setMotion({k: 0, press: 0, open: 1, glow: 0, neck: 0});
        this._state.clear();
    }
}
