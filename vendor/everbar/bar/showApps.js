// SPDX-License-Identifier: GPL-2.0-or-later
// The button that opens the app grid.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';
import * as AppDisplay from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {rectOf} from './layout.js';
import {showAppsMenu} from './menus.js';

export const ShowApps = GObject.registerClass(class EverbarShowApps extends St.Button {
    _init(view) {
        super._init({
            name: 'everbarShowApps', style_class: 'everbar-task everbar-show-apps', accessible_name: _('Show Apps'),
            can_focus: true, track_hover: true, reactive: true, y_expand: true,
        });
        this.view = view;
        this.scope = new Scope();
        this._container = new St.Widget({
            style_class: 'everbar-tile', layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true,
        });
        this._icon = new St.Icon({
            style_class: 'everbar-show-apps-icon', x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
        });
        this._container.add_child(this._icon);
        this.set_child(this._container);
        this.connect('clicked', () => this._toggle());
        const right = new Clutter.ClickGesture({required_button: Clutter.BUTTON_SECONDARY, recognize_on_press: true});
        right.connect('recognize', () => showAppsMenu(view, this).open());
        this.add_action(right);
        this._delegate = this;
        this.connect('notify::hover', () => view.bar.previews.hoverTooltip(this, this.accessible_name));
        this.connect('destroy', () => {
            this._endOver();
            view.bar.previews.hideTooltip(this);
            this.scope.dispose();
        });
        this.scope.connect(Main.overview, 'item-drag-end', () => this._endOver(),
            'item-drag-cancelled', () => this._endOver());
        this.scope.connect(Main.overview.dash.showAppsButton, 'notify::checked', () => this._updateOn());
        this.scope.connect(Main.overview, 'hidden', () => this._updateOn());
        view.options.watch(this.scope, ['show-apps-icon-file', 'show-apps-icon-side-padding', 'appicon-padding'],
            () => this.configure());
    }

    get _open() {
        return Main.overview.visible && Main.overview.dash.showAppsButton.checked;
    }

    _updateOn() {
        this[this._open ? 'add_style_class_name' : 'remove_style_class_name']('focused');
    }

    _toggle() {
        this.view.bar.previews.close(true);
        if (this._open && this.view.bar.overview.screen === this.view.screen.index)
            Main.overview.hide();
        else
            this._showGrid();
    }

    _showGrid() {
        this.view.bar.overview.showApps(this.view);
    }

    get iconRect() {
        return rectOf(this._container);
    }

    // ---- a pinned app dropped here is no longer pinned --------------------

    _canUnpin(source) {
        const {apps} = this.view.bar;
        return source instanceof AppDisplay.AppIcon && !this.view.options.get('taskbar-locked') &&
            apps.isFavorite(source.app.get_id()) && apps.canPin(source.app);
    }

    handleDragOver(source) {
        if (!this._canUnpin(source))
            return DND.DragMotionResult.CONTINUE;
        if (!this._over) {
            this._over = {dragMotion: event => {
                if (event.targetActor !== this && !this.contains(event.targetActor))
                    this._endOver();
                return DND.DragMotionResult.CONTINUE;
            }};
            DND.addDragMonitor(this._over);
            this.add_style_class_name('drop');
            this.view.bar.previews.showTooltip(this, _('Unpin'));
        }
        return DND.DragMotionResult.MOVE_DROP;
    }

    _endOver() {
        if (!this._over)
            return;
        DND.removeDragMonitor(this._over);
        this._over = null;
        this.remove_style_class_name('drop');
        this.view.bar.previews.hideTooltip(this);
    }

    acceptDrop(source) {
        this._endOver();
        if (!this._canUnpin(source))
            return false;
        this.view.bar.apps.unpin(source.app.get_id());
        return true;
    }

    configure() {
        const {options: o, vertical, size, scale: s} = this.view;
        const file = o.get('show-apps-icon-file');
        const own = file ? Gio.File.new_for_path(file.replace(/^file:\/\//, '')) : null;
        this._icon.gicon = own?.query_exists(null)
            ? new Gio.FileIcon({file: own}) : new Gio.ThemedIcon({name: 'view-app-grid-symbolic'});
        this._icon.icon_size = own ? Math.max(12, size - 2 * o.get('appicon-padding')) : Math.round(size / 2);
        const inset = size >= 40 ? 3 : 2;
        const side = o.get('show-apps-icon-side-padding') / 2;
        this._container.style = vertical ? `margin: ${side}px ${inset}px;` : `margin: ${inset}px ${side}px;`;
        // In the column of the apps' icons, where the bar is wide enough for titles.
        this._container.x_align = vertical && this.view.thickness > size ? Clutter.ActorAlign.START : Clutter.ActorAlign.CENTER;
        const tile = (size - 2 * inset) * s;
        this._container.set_size(tile, tile);
    }
});
