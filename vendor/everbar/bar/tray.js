// SPDX-License-Identifier: GPL-2.0-or-later
// The size and spacing of GNOME's own icons on the bar, for people who set them. Nothing is touched
// while the settings are at "as the theme has it".
import St from 'gi://St';

import {Scope} from '../shared/scope.js';

const KEYS = ['tray-size', 'leftbox-size', 'tray-padding', 'leftbox-padding', 'status-icon-padding'];

export class TrayStyle {
    constructor(view) {
        this.view = view;
        this.scope = new Scope();
        this._styled = new Map();     // actor -> its own style before ours
        this._queue = this.scope.beforeRedraw(() => this._apply());
        view.options.watch(this.scope, KEYS, () => this.update());
        for (const box of ['_leftBox', '_centerBox', '_rightBox']) {
            this.scope.connect(view.panel[box], 'child-added', () => {
                if (this._wanted())
                    this._queue();
            });
        }
    }

    _wanted() {
        const o = this.view.options;
        return o.get('tray-size') > 0 || o.get('leftbox-size') > 0 || o.get('tray-padding') >= 0 ||
            o.get('leftbox-padding') >= 0 || o.get('status-icon-padding') >= 0;
    }

    update() {
        this._restore();
        if (this._wanted())
            this._queue();
    }

    _apply() {
        const {panel, options, vertical, items} = this.view;
        const status = options.get('status-icon-padding');
        const byId = id => items.filter(i => i.id === id).map(i => i.actor);
        this._style(panel._leftBox, options.get('leftbox-size'), options.get('leftbox-padding'), -1, vertical);
        for (const box of [panel._centerBox, panel._rightBox, ...byId('dateMenu'), ...byId('systemMenu')])
            this._style(box, options.get('tray-size'), options.get('tray-padding'), status, vertical);
    }

    _style(actor, size, padding, status, vertical) {
        let css = '';
        if (actor instanceof St.Icon) {
            if (size > 0)
                css += `icon-size: ${size}px;`;
            if (status >= 0 && actor.has_style_class_name('system-status-icon'))
                css += `padding: ${vertical ? `${status}px 0` : `0 ${status}px`};`;
        } else if (actor instanceof St.Label && size > 0) {
            css += `font-size: ${size}px;`;
        } else if (padding >= 0 && actor instanceof St.Widget && actor.has_style_class_name('panel-button')) {
            css += `-natural-hpadding: ${padding}px; -minimum-hpadding: ${Math.min(padding, 6)}px;`;
        }
        if (css)
            this._set(actor, css);
        for (const child of actor.get_children())
            this._style(child, size, padding, status, vertical);
    }

    _set(actor, css) {
        if (!this._styled.has(actor)) {
            this._styled.set(actor, actor.get_style());
            this.scope.connect(actor, 'destroy', () => this._styled.delete(actor));
        }
        const before = this._styled.get(actor);
        actor.set_style(before ? `${before}; ${css}` : css);
    }

    _restore() {
        for (const [actor, style] of this._styled) {
            this.scope.release(actor);
            actor.set_style(style);
        }
        this._styled.clear();
    }

    destroy() {
        this._restore();
        this.scope.dispose();
    }
}
