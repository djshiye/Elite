// SPDX-License-Identifier: GPL-2.0-or-later
// Draws the marks of a running app along one edge of its button.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as Color from './color.js';
import {isVertical} from './layout.js';
import {marks, touchesEdge} from './marks.js';

const FOCUS_MS = 220;
const mix = (a, b, t) => ({
    r: a.r + (b.r - a.r) * t, g: a.g + (b.g - a.g) * t, b: a.b + (b.b - a.b) * t, a: a.a + (b.a - a.a) * t,
});

function roundedRect(cr, x, y, w, h, r) {
    r = Math.min(r, w / 2, h / 2);
    if (r <= 0) {
        cr.rectangle(x, y, w, h);
        return;
    }
    cr.newSubPath();
    cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
    cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    cr.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI);
    cr.closePath();
}

export const MarksArea = GObject.registerClass(class EverbarMarks extends St.DrawingArea {
    _init(options) {
        super._init({style_class: 'everbar-marks', x_expand: true, y_expand: true, reactive: false});
        this._options = options;
        this._windows = 0;
        this._focused = false;
        this._dominant = null;
        this._focus = new St.Adjustment({actor: this, lower: 0, upper: 1, value: 0});
        this._focus.connect('notify::value', () => this.queue_repaint());
    }

    /** windows: how many; focused; dominant: the icon's colour, or null. */
    show_(windows, focused, dominant = null) {
        if (windows === this._windows && focused === this._focused && dominant === this._dominant)
            return;
        const first = !this._windows;
        const isOther = windows !== this._windows || dominant !== this._dominant;
        this._windows = windows;
        this._dominant = dominant;
        this.visible = windows > 0;
        // The colours can depend on both. Only now that they are known: it may be drawn right away.
        if (isOther)
            this.restyle();
        if (focused !== this._focused) {
            this._focused = focused;
            if (first || !this._options.get('animate-app-switch')) {
                this._focus.remove_transition('value');
                this._focus.value = focused ? 1 : 0;
            } else {
                this._focus.ease(focused ? 1 : 0, {duration: FOCUS_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
            }
        }
    }

    /** The icon is in the middle of a wide button, and the marks go there too. */
    setCentered(centered) {
        if (centered === Boolean(this._centered))
            return;
        this._centered = centered;
        this.queue_repaint();
    }

    /** A progress bar is at the lower edge, where the marks usually are. */
    makeWay(on) {
        this._away = on;
        this.queue_repaint();
    }

    /** Another setting or theme: what _look() keeps is out of date. */
    restyle() {
        this._kept = null;
        this.queue_repaint();
    }

    vfunc_style_changed() {
        this._kept = null;
        super.vfunc_style_changed();
    }

    // The settings and colours, worked out once for all frames of an animation.
    _look() {
        const o = this._options;
        this._kept ??= {
            edge: o.get('dot-position'), size: o.get('dot-size') * St.ThemeContext.get_for_stage(global.stage).scale_factor,
            on: o.get('dot-style-focused'), off: o.get('dot-style-unfocused'), ...this._colors(),
        };
        return this._kept;
    }

    _colors() {
        const o = this._options;
        const n = Math.max(1, Math.min(4, this._windows));
        const theme = this.get_theme_node();
        const fromTheme = ([found, c], fallback) => (found
            ? {r: c.red, g: c.green, b: c.blue, a: c.alpha / 255} : fallback);
        const quiet = fromTheme(theme.lookup_color('-everbar-quiet-color', true), {r: 200, g: 200, b: 205, a: 0.7});
        let focused = fromTheme(theme.lookup_color('color', true), {r: 53, g: 132, b: 228, a: 1});
        let other = quiet;
        if (o.get('dot-color-dominant') && this._dominant) {
            focused = this._dominant;
            other = {...this._dominant, a: 0.65};
        } else if (o.get('dot-color-override')) {
            focused = Color.parse(o.get(`dot-color-${n}`)) ?? focused;
            other = o.get('dot-color-unfocused-different')
                ? Color.parse(o.get(`dot-color-unfocused-${n}`)) ?? other : focused;
        }
        return {focused, other};
    }

    vfunc_repaint() {
        const cr = this.get_context();
        try {
            this._draw(cr);
        } finally {
            cr.$dispose();
        }
    }

    _draw(cr) {
        if (!this._windows)
            return;
        const [width, height] = this.get_surface_size();
        const s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const {edge, size, on, off, focused, other} = this._look();
        if (this._away && edge === 'BOTTOM')
            return;
        const vertical = isVertical(edge);
        // Under a title, small marks stay with the icon they belong to; a line runs along the whole button.
        const short = !vertical && !this._centered && this.iconLength && this.iconLength < width ? this.iconLength : 0;
        const mirrored = short && this.get_text_direction() === Clutter.TextDirection.RTL;
        const focus = this._focus.value;

        const paint = (style, alpha, color) => {
            if (alpha <= 0)
                return;
            const line = touchesEdge(style);
            const inset = line ? 0 : s;
            const length = vertical ? height : !line && short || width;
            const from = mirrored && !line ? width - length : 0;
            for (const m of marks(style, {length, size, windows: this._windows, focus})) {
                const [x, y] = {
                    TOP: [from + m.at, inset], BOTTOM: [from + m.at, height - m.thick - inset],
                    LEFT: [inset, m.at], RIGHT: [width - m.thick - inset, m.at],
                }[edge];
                cr.setSourceRGBA(color.r * m.shade / 255, color.g * m.shade / 255, color.b * m.shade / 255, color.a * alpha);
                roundedRect(cr, x, y, vertical ? m.thick : m.length, vertical ? m.length : m.thick, m.round);
                cr.fill();
            }
        };
        if (on === off) {
            paint(on, 1, mix(other, focused, focus));
        } else {
            paint(off, 1 - focus, other);
            paint(on, focus, focused);
        }
    }
});
