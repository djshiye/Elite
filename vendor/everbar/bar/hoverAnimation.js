// SPDX-License-Identifier: GPL-2.0-or-later
// Icons that move under the pointer: SIMPLE lifts one, RIPPLE also stirs its neighbours, PLANK makes them
// grow the way a dock does. Off by default (and Everglass has its own).
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {hoverShape} from './hoverShape.js';

const DIRECTION = {TOP: [0, 1], BOTTOM: [0, -1], LEFT: [1, 0], RIGHT: [-1, 0]};

export class HoverAnimation {
    constructor(taskbar) {
        this._taskbar = taskbar;
        this._moved = new Set();
        const {scope, options} = taskbar;
        const keys = ['animate-appicon-hover', 'animate-appicon-hover-animation-type'];
        options.watch(scope, keys, () => this._configure());
        this._configure();
    }

    get _on() {
        return this._taskbar.options.get('animate-appicon-hover') && St.Settings.get().enable_animations;
    }

    // Plank follows the pointer itself, not just which icon it is on.
    _configure() {
        this._reset();
        const {scope, options} = this._taskbar;
        const box = this._taskbar._box;
        const follow = this._on && options.get('animate-appicon-hover-animation-type') === 'PLANK';
        if (this._following)
            scope.release(box);
        this._following = follow;
        box.reactive = follow;
        if (follow)
            scope.connect(box, 'motion-event', () => this._plank(), 'leave-event', () => this._leaveSoon());
    }

    hover(button) {
        if (!this._on || this._following)
            return;
        if (button.hover)
            this._apply(button);
        else
            this._leaveSoon();
    }

    _leaveSoon() {
        const {scope} = this._taskbar;
        this._leave = scope.cancel(this._leave);
        this._leave = scope.timeout(60, () => {
            this._leave = 0;
            if (!this._taskbar.buttons.some(b => b.hover))
                this._reset();
        });
    }

    _settings(type) {
        const {options} = this._taskbar;
        const get = name => options.get(`animate-appicon-hover-animation-${name}`)[type];
        return {
            type, convexity: get('convexity') ?? 1, duration: get('duration') ?? 160, extent: get('extent') ?? 1,
            rotation: get('rotation') ?? 0, travel: get('travel') ?? 0, zoom: get('zoom') ?? 1,
        };
    }

    _apply(button) {
        this._leave = this._taskbar.scope.cancel(this._leave);
        const {buttons} = this._taskbar;
        const at = buttons.indexOf(button);
        const o = this._settings(this._taskbar.options.get('animate-appicon-hover-animation-type'));
        buttons.forEach((b, i) => this._move(b, hoverShape(o, i - at), o.duration));
    }

    _plank() {
        this._leave = this._taskbar.scope.cancel(this._leave);
        const {buttons, view} = this._taskbar;
        const [px, py] = global.get_pointer();
        const o = this._settings('PLANK');
        for (const b of buttons) {
            const [x, y] = b.get_transformed_position();
            const pitch = view.vertical ? b.height : b.width;
            if (!pitch)
                continue;
            const middle = (view.vertical ? y : x) + pitch / 2;
            this._move(b, hoverShape(o, (middle - (view.vertical ? py : px)) / pitch), o.duration);
        }
    }

    _move(button, {lift, zoom, rotation}, duration) {
        const target = button._iconContainer;
        const [dx, dy] = DIRECTION[this._taskbar.view.edge];
        const far = lift * button.iconSize * this._taskbar.view.scale;
        target.set_pivot_point(dx ? (dx > 0 ? 0 : 1) : 0.5, dy ? (dy > 0 ? 0 : 1) : 0.5);
        if (lift || zoom !== 1 || rotation)
            this._moved.add(button);
        else if (!this._moved.delete(button))
            return;
        target.remove_all_transitions();
        target.ease({
            translation_x: dx * far, translation_y: dy * far, scale_x: zoom, scale_y: zoom, rotation_angle_z: rotation,
            duration, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _reset() {
        for (const b of [...this._moved])
            this._move(b, {lift: 0, zoom: 1, rotation: 0}, 160);
        this._moved.clear();
    }

    destroy() {
        this._moved.clear();
    }
}
