// SPDX-License-Identifier: GPL-2.0-or-later
// How the bar itself looks. With the default settings that is stylesheet.css alone, so a theme (Everglass)
// can restyle it like any part of GNOME. What a person sets by hand is painted by a sheet behind the bar's
// things; the opacity can follow the windows near the bar.
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import * as Color from './color.js';
import {isVertical} from './layout.js';
import {setClass, setClasses} from './styleClass.js';

export const STYLE_KEYS = [
    'global-border-radius', 'trans-use-custom-bg', 'trans-bg-color', 'trans-use-custom-opacity', 'trans-panel-opacity',
    'trans-use-dynamic-opacity', 'trans-dynamic-behavior', 'trans-dynamic-distance', 'trans-dynamic-anim-target',
    'trans-use-custom-gradient', 'trans-gradient-top-color', 'trans-gradient-top-opacity',
    'trans-gradient-bottom-color', 'trans-gradient-bottom-opacity', 'trans-use-border', 'trans-border-width',
    'trans-border-use-custom-color', 'trans-border-custom-color',
];
const RADIUS = 4, ROUNDEST = 5;   // px for each step of the "round corners" setting
const INNER = {TOP: 'bottom', BOTTOM: 'top', LEFT: 'right', RIGHT: 'left'};
const DEFAULT = {r: 24, g: 25, b: 29, a: 0.86}, DEFAULT_LIGHT = {r: 250, g: 250, b: 251, a: 0.86};

export class BarStyle {
    constructor(view) {
        this.view = view;
        this.scope = new Scope();
        this._sheet = null;
        this.alpha = 1;
        this._near = false;
        view.options.watch(this.scope, STYLE_KEYS, this.scope.beforeRedraw(() => this.update()));
        this.scope.connect(view.panel, 'style-changed', () => this._readLight());
        this.scope.connect(St.Settings.get(), 'notify::color-scheme', () => this.update());
        this.scope.connect(Main.overview, 'showing', () => this._setAlpha(), 'hiding', () => this._setAlpha());
    }

    /** Dark text on the bar: the marks and the hover colours turn dark too. */
    _readLight() {
        const {panel} = this.view;
        if (!panel.get_stage())
            return;
        const {red, green, blue} = panel.get_theme_node().get_foreground_color();
        const light = Color.brightness({r: red, g: green, b: blue}) < 0.5;
        if (light === this.light)
            return;
        this.light = light;
        setClass(panel, 'on-light', light);
        this.view.taskbar?.restyle();
    }

    get _custom() {
        const o = this.view.options;
        return ['trans-use-custom-bg', 'trans-use-custom-opacity', 'trans-use-dynamic-opacity',
            'trans-use-custom-gradient', 'trans-use-border'].some(k => o.get(k));
    }

    /** The bar's style classes for these settings, {name: on}. */
    get classes() {
        const {view} = this, o = view.options;
        const radius = o.get('global-border-radius');
        const classes = {
            'everbar-custom': this._custom,
            'everbar-floating': radius || view.length !== 100 || o.get('panel-side-margins') || o.get('panel-top-bottom-margins'),
        };
        for (let step = 1; step <= ROUNDEST; step++)
            classes[`everbar-round-${step}`] = step === radius;
        return classes;
    }

    update() {
        const {view} = this;
        const o = view.options;
        const radius = o.get('global-border-radius');
        setClasses(view.panel, this.classes);
        this._watchWindows();
        if (!this._custom) {
            this._sheet?.destroy();
            this._sheet = null;
            this._readLight();
            return;
        }
        if (!this._sheet) {
            this._sheet = new St.Widget({name: 'everbar-background', reactive: false});
            this._sheet.connect('destroy', () => (this._sheet = null));
            view.panel.insert_child_at_index(this._sheet, 0);
        }
        this._paint();
        this._setAlpha(false);
        this._readLight();
    }

    _paint() {
        const o = this.view.options;
        const {edge} = this.view;
        const dark = Main.getStyleVariant() !== 'light';
        const base = (o.get('trans-use-custom-bg') && Color.parse(o.get('trans-bg-color'))) || (dark ? DEFAULT : DEFAULT_LIGHT);
        this._base = {...base, a: 1};
        const css = [`border-radius: ${o.get('global-border-radius') * RADIUS}px`];
        if (o.get('trans-use-border')) {
            const color = (o.get('trans-border-use-custom-color') && Color.safe(o.get('trans-border-custom-color'))) ||
                (dark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.12)');
            const width = o.get('trans-border-width');
            const {length} = this.view;
            const floating = o.get('panel-top-bottom-margins') > 0 || o.get('global-border-radius') > 0 && length !== 100;
            css.push(floating ? `border: ${width}px solid ${color}` : `border-${INNER[edge]}: ${width}px solid ${color}`);
        }
        this._css = css;
        this._apply(this.alpha);
    }

    _apply(alpha) {
        if (!this._sheet || !this._css)
            return;
        const o = this.view.options;
        const css = [...this._css];
        if (o.get('trans-use-custom-gradient')) {
            // The gradient lies over the bar's colour; St paints one background, so mix the two.
            const over = (key, opacity) => {
                const c = Color.parse(o.get(key)) ?? {r: 0, g: 0, b: 0, a: 1};
                const a = o.get(opacity), out = a + alpha * (1 - a);
                const mix = k => (out ? Math.round((c[k] * a + this._base[k] * alpha * (1 - a)) / out) : 0);
                return Color.css({r: mix('r'), g: mix('g'), b: mix('b'), a: out});
            };
            css.push(`background-gradient-direction: ${isVertical(this.view.edge) ? 'horizontal' : 'vertical'}`,
                `background-gradient-start: ${over('trans-gradient-top-color', 'trans-gradient-top-opacity')}`,
                `background-gradient-end: ${over('trans-gradient-bottom-color', 'trans-gradient-bottom-opacity')}`);
        } else {
            css.push(`background-color: ${Color.css(Color.withAlpha(this._base, alpha))}`);
        }
        this._sheet.set_style(css.join('; '));
    }

    /** The opacity the settings ask for right now. */
    get wantedAlpha() {
        const o = this.view.options;
        const still = o.get('trans-use-custom-opacity') ? o.get('trans-panel-opacity') : DEFAULT.a;
        if (!o.get('trans-use-dynamic-opacity') || Main.overview.visibleTarget)
            return still;
        return this._near ? o.get('trans-dynamic-anim-target') : still;
    }

    _setAlpha(animate = true) {
        if (!this._sheet)
            return;
        const target = this.wantedAlpha;
        const from = this.alpha;
        this._fade?.stop();
        this._fade = null;
        const duration = this.view.options.get('trans-dynamic-anim-time');
        if (!animate || Math.abs(from - target) < 0.004 || !duration || !St.Settings.get().enable_animations) {
            this.alpha = target;
            this._apply(target);
            return;
        }
        const fade = new Clutter.Timeline({actor: this._sheet, duration, progress_mode: Clutter.AnimationMode.EASE_IN_OUT_QUAD});
        fade.connect('new-frame', () => {
            this.alpha = from + (target - from) * fade.get_progress();
            this._apply(this.alpha);
        });
        this._fade = fade;
        fade.start();
    }

    _watchWindows() {
        const {view} = this;
        const o = view.options;
        const want = o.get('trans-use-dynamic-opacity');
        this._watch?.stop();
        this._watch = null;
        if (want) {
            this._watch = view.bar.windows.watch({
                monitor: view.screen.index,
                rect: () => view.rect,
                mode: o.get('trans-dynamic-behavior'),
                distance: o.get('trans-dynamic-distance') * view.scale,
                changed: near => {
                    this._near = near;
                    this._setAlpha();
                },
            });
            this._near = this._watch.near;
        }
    }

    placed() {
        this._watch?.check();
    }

    allocate(width, height) {
        this._sheet?.allocate(new Clutter.ActorBox({x1: 0, y1: 0, x2: width, y2: height}));
    }

    destroy() {
        this._fade?.stop();
        this._watch?.stop();
        this.scope.dispose();
        this._sheet?.destroy();
        this._sheet = null;
        setClasses(this.view.panel, Object.fromEntries(['on-light', ...Object.keys(this.classes)].map(name => [name, false])));
    }
}
