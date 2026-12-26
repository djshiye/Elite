// SPDX-License-Identifier: GPL-2.0-or-later
// Resting on a window's picture shows the window itself where it is, with the others faded.
// The real windows are never touched: a sheet over them shows the wallpaper, a faint copy of the windows and the
// one window. When the sheet goes, everything is as it was.
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const FADE_MS = 180;

/** One screen's wallpaper once more. Not a clone: GNOME leaves the wallpaper out behind the solid part of windows. */
function wallpaper({backgroundActor: real, _monitorIndex: monitor}) {
    const {x, y, width, height} = Main.layoutManager.monitors[monitor];
    const actor = new Meta.BackgroundActor({meta_display: global.display, monitor, x, y, width, height});
    actor.content.background = real.content.background;
    return actor;
}

export class Peek {
    constructor(previews) {
        this._previews = previews;
        this.scope = previews.scope;
        this.window = null;
    }

    request(window) {
        const o = this._previews.options;
        if (!o.get('peek-mode'))
            return;
        this._wait = this.scope.cancel(this._wait);
        this._leave = this.scope.cancel(this._leave);
        if (this.window === window)
            return;
        // Once peeking, the next window comes up without a wait.
        this._wait = this.scope.timeout(this.window ? 40 : o.get('enter-peek-mode-timeout'), () => {
            this._wait = 0;
            this._show(window);
        });
    }

    /** The pointer left a picture; the next one may follow at once. */
    cancel() {
        this._wait = this.scope.cancel(this._wait);
        if (!this.window || this._leave)
            return;
        this._leave = this.scope.timeout(120, () => {
            this._leave = 0;
            this.end();
        });
    }

    _show(window) {
        const actor = window.get_compositor_private();
        if (!actor)
            return;
        const duration = St.Settings.get().enable_animations ? FADE_MS : 0;
        if (!this._sheet) {
            const {width, height} = global.stage;
            this._sheet = new Clutter.Actor({name: 'everbar-peek', reactive: false, opacity: 0, width, height});
            Main.layoutManager._bgManagers.forEach(manager => this._sheet.add_child(wallpaper(manager)));
            this._sheet.add_child(new Clutter.Clone({
                source: global.window_group, opacity: this._previews.options.get('peek-mode-opacity'),
            }));
            Main.uiGroup.insert_child_above(this._sheet, global.window_group);
            this._sheet.ease({opacity: 255, duration, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        }
        const before = this._clone;
        const buffer = window.get_buffer_rect();
        this._clone = new Clutter.Clone({
            source: actor, x: buffer.x, y: buffer.y, width: buffer.width, height: buffer.height, opacity: before ? 0 : 255,
        });
        this._sheet.add_child(this._clone);
        if (before) {
            this._clone.ease({opacity: 255, duration, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onComplete: () => before.destroy()});
        }
        this.window = window;
    }

    end(now = false) {
        this._wait = this.scope.cancel(this._wait);
        this._leave = this.scope.cancel(this._leave);
        this.window = null;
        this._clone = null;
        const sheet = this._sheet;
        this._sheet = null;
        if (!sheet)
            return;
        sheet.remove_all_transitions();
        if (now || !St.Settings.get().enable_animations)
            sheet.destroy();
        else
            sheet.ease({opacity: 0, duration: FADE_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onStopped: () => sheet.destroy()});
    }

    destroy() {
        this.end(true);
    }
}
