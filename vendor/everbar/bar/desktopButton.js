// SPDX-License-Identifier: GPL-2.0-or-later
// The thin button at the end of the bar: shows the desktop.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {Scope} from '../shared/scope.js';
import * as Color from './color.js';

export const DesktopButton = GObject.registerClass(class EverbarDesktop extends St.Button {
    _init(view) {
        super._init({
            name: 'everbarDesktop', style_class: 'everbar-desktop', accessible_name: _('Show Desktop'),
            can_focus: true, track_hover: true, reactive: true,
        });
        this.view = view;
        this.scope = new Scope();
        this._line = new St.Widget({style_class: 'everbar-desktop-line'});
        this.set_child(this._line);
        this.connect('clicked', () => {
            this._endPeek();
            view.bar.actions.toggleDesktop();
        });
        this.connect('notify::hover', () => this._onHover());
        this.connect('destroy', () => {
            this._endPeek();
            this.scope.dispose();
        });
        view.options.watch(this.scope, ['showdesktop-button-width', 'desktop-line-use-custom-color',
            'desktop-line-custom-color'], () => this.configure());
    }

    configure() {
        const {options: o, vertical} = this.view;
        const width = o.get('showdesktop-button-width') * this.view.scale;
        this.set_size(vertical ? -1 : width, vertical ? width : -1);
        this._line.set({
            x_expand: true, y_expand: true,
            x_align: vertical ? Clutter.ActorAlign.FILL : Clutter.ActorAlign.START,
            y_align: vertical ? Clutter.ActorAlign.START : Clutter.ActorAlign.FILL,
        });
        const line = this.view.scale;
        this._line.set_size(vertical ? -1 : line, vertical ? line : -1);
        const color = o.get('desktop-line-use-custom-color') && Color.safe(o.get('desktop-line-custom-color'));
        this._line.style = color ? `background-color: ${color};` : null;
    }

    // Resting on the button shows the desktop until the pointer leaves.
    _onHover() {
        const {options: o} = this.view;
        this._wait = this.scope.cancel(this._wait);
        if (!this.hover) {
            this._endPeek();
        } else if (o.get('show-showdesktop-hover')) {
            this._wait = this.scope.timeout(o.get('show-showdesktop-delay'), () => {
                this._wait = 0;
                this._peek();
            });
        }
    }

    _peek() {
        this._faded = new Map(global.get_window_actors().filter(a => a.visible && !a.meta_window.is_override_redirect())
            .map(a => [a, a.get_transition('opacity')?.interval.peek_final_value() ?? a.opacity]));
        for (const actor of this._faded.keys())
            this._fade(actor, 0);
    }

    _endPeek() {
        for (const [actor, opacity] of this._faded ?? []) {
            if (actor.get_stage())
                this._fade(actor, opacity);
        }
        this._faded = null;
    }

    _fade(actor, opacity) {
        actor.ease({
            opacity, duration: this.view.options.get('show-showdesktop-time'), mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }
});
