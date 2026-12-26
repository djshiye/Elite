// SPDX-License-Identifier: GPL-2.0-or-later
// The name of a button in the menu, shown over it after pointing at it for a moment or reaching it with the keyboard.
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const DELAY = 350;      // in milliseconds
const FADE = 120;
const GAP = 6;          // in pixels

export class Tooltip {
    constructor(scope) {
        this._scope = scope;
        this._label = null;
        this._timer = 0;
        this.isOn = true;
        scope.add(() => this.hide());
    }

    /** Shows the button's name when it is pointed at. */
    watch(button) {
        const update = () => {
            if (button.hover || button.has_key_focus())
                this._wait(button);
            else if (this._of === button)
                this.hide();
        };
        button.connect('notify::hover', update);
        button.connect('key-focus-in', update);
        button.connect('key-focus-out', update);
        button.connect('clicked', () => this.hide());
        button.connect('notify::mapped', () => {
            if (!button.mapped && this._of === button)
                this.hide();
        });
    }

    _wait(button) {
        if (!this.isOn || this._of === button)
            return;
        this.hide();
        this._of = button;
        this._timer = this._scope.timeout(DELAY, () => {
            this._timer = 0;
            this._show(button);
        });
    }

    _show(button) {
        const label = new St.Label({style_class: 'dash-label', text: button.accessible_name, opacity: 0});
        this._label = label;
        Main.layoutManager.uiGroup.add_child(label);
        const [x, y] = button.get_transformed_position();
        const [width, height] = button.get_transformed_size();
        const [, , labelWidth, labelHeight] = label.get_preferred_size();
        const monitor = Main.layoutManager.findMonitorForActor(button) ?? Main.layoutManager.primaryMonitor;
        const gap = GAP * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const left = Math.clamp(x + (width - labelWidth) / 2, monitor.x + gap, monitor.x + monitor.width - labelWidth - gap);
        const above = y - labelHeight - gap;
        label.set_position(Math.round(left), Math.round(above > monitor.y ? above : y + height + gap));
        label.ease({opacity: 255, duration: FADE, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    hide() {
        this._timer = this._scope.cancel(this._timer);
        this._of = null;
        this._label?.destroy();
        this._label = null;
    }
}
