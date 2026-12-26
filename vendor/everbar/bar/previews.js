// SPDX-License-Identifier: GPL-2.0-or-later
// The pictures of an app's windows that come up over its button, and the small name tag for apps without any.
// One pop-up for all screens: it moves to the app under the pointer.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {Scope} from '../shared/scope.js';
import {gnomeSettings} from '../shared/settings.js';
import {closeWindows} from './actions.js';
import * as Color from './color.js';
import {allocateWithGuests} from './guests.js';
import {contains, isVertical, placePopup} from './layout.js';
import {Peek} from './peek.js';
import {fitPreview} from './previewSize.js';
import {stepOf} from './scroll.js';
import {fontSize, oneLine} from './text.js';

const GAP = 8, SLIDE = 10;
const TOOLTIP_MS = 350;
const LEAVE_MS = 180;
const SWITCH_MS = 60;       // with the pop-up open, the next app's windows come up at once

const animated = () => St.Settings.get().enable_animations;

/** One window: its picture, its name and a close button. */
const Preview = GObject.registerClass(class EverbarPreview extends St.Button {
    _init(popup, window, app) {
        super._init({
            style_class: 'everbar-preview', track_hover: true, can_focus: true,
            button_mask: St.ButtonMask.PRIMARY | St.ButtonMask.MIDDLE,
            accessible_name: window.title ?? app.get_name(),
        });
        this.popup = popup;
        this.window = window;
        this.app = app;
        const {options: o} = popup;
        this._box = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true, y_expand: true});
        this.set_child(this._box);

        this._picture = new St.Widget({style_class: 'everbar-preview-picture', clip_to_allocation: false});
        this._holder = new St.Widget({clip_to_allocation: true});
        this._picture.add_child(this._holder);
        // A fine line around the picture: a dark window doesn't melt into a dark pop-up.
        this._edge = new St.Widget({style_class: 'everbar-preview-edge', reactive: false});
        this._picture.add_child(this._edge);
        this._box.add_child(this._picture);
        this._header = this._makeHeader(o);
        if (o.get('window-preview-title-position') === 'BOTTOM') {
            this._box.add_child(this._header);
            this._header.add_style_class_name('below');
        } else {
            this._box.insert_child_at_index(this._header, 0);
        }

        this.connect('notify::hover', () => this._onHover());
        this.connect('clicked', (_b, button) => {
            if (button === Clutter.BUTTON_MIDDLE) {
                if (o.get('preview-middle-click-close'))
                    closeWindows([window]);
                return;
            }
            popup.owner.close(o.get('window-preview-hide-immediate-click'));
            Main.activateWindow(window);
        });
        const right = new Clutter.ClickGesture({required_button: Clutter.BUTTON_SECONDARY, recognize_on_press: true});
        right.connect('recognize', () => {
            const {x, y} = right.get_coords_abs();
            popup.owner.windowMenu(this, x, y);
        });
        this.add_action(right);
        window.connectObject(
            'notify::title', () => (this._title.text = oneLine(window.title)),
            'workspace-changed', () => popup.owner.showWorkspaces(),
            'size-changed', () => popup.owner.relayout(),
            'unmanaged', () => popup.owner.windowGone(this), this);
        this._setClone();
    }

    _makeHeader(o) {
        const header = new St.BoxLayout({style_class: 'everbar-preview-header'});
        const size = o.get('window-preview-use-custom-icon-size') ? o.get('window-preview-custom-icon-size') : 16;
        const icon = this.app.create_icon_texture(size);
        icon.y_align = Clutter.ActorAlign.CENTER;
        this._title = new St.Label({
            style_class: 'everbar-preview-title', text: oneLine(this.window.title),
            x_expand: true, y_align: Clutter.ActorAlign.CENTER,
        });
        this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const css = [];
        if (o.get('window-preview-manual-styling') || o.settings.get_user_value('window-preview-title-font-size') !== null)
            css.push(fontSize(o.get('window-preview-title-font-size')));
        const weight = o.get('window-preview-title-font-weight');
        if (weight !== 'inherit')
            css.push(`font-weight: ${weight}`);
        const color = Color.safe(o.get('window-preview-title-font-color'));
        if (color)
            css.push(`color: ${color}`);
        this._title.style = css.join('; ') || null;
        this._close = new St.Button({
            style_class: 'everbar-preview-close', can_focus: true, accessible_name: _('Close'),
            y_align: Clutter.ActorAlign.CENTER, child: new St.Icon({icon_name: 'window-close-symbolic'}),
        });
        this._close.connect('clicked', () => closeWindows([this.window]));
        this._close.visible = this.window.can_close();
        this._workspace = new St.Label({
            style_class: 'everbar-preview-workspace', visible: false, y_align: Clutter.ActorAlign.CENTER,
        });
        const title = o.get('window-preview-show-title');
        icon.visible = title;
        this._title.visible = title;
        header.visible = title;
        header.add_child(icon);
        header.add_child(this._workspace);
        header.add_child(this._title);
        // On the side where windows have theirs.
        const [start] = (gnomeSettings('org.gnome.desktop.wm.preferences')?.get_string('button-layout') ?? '').split(':');
        this._closeAtStart = start.split(',').includes('close');
        if (title) {
            header.insert_child_at_index(this._close, this._closeAtStart ? 0 : -1);
        } else {
            this._close.add_style_class_name('over');
            this._picture.add_child(this._close);
        }
        return header;
    }

    /** The number of the window's workspace, where that tells it from the others. */
    showWorkspace(on) {
        const workspace = on && !this.window.is_on_all_workspaces() ? this.window.get_workspace() : null;
        this._workspace.visible = Boolean(workspace);
        if (workspace)
            this._workspace.text = String(workspace.index() + 1);
        this._header.visible = this._title.visible || this._workspace.visible;
    }

    /** The window is closed: the picture folds up, then `done`. */
    leave(done) {
        this.leaving = true;
        this.reactive = false;
        this.window.disconnectObject(this);
        this._clone?.destroy();
        this._clone = null;
        if (!animated() || !this.mapped) {
            this.destroy();
            done();
            return;
        }
        const vertical = isVertical(this.popup.owner.view?.edge);
        this.set_size(...this.get_size());
        this.clip_to_allocation = true;
        this.connect(vertical ? 'notify::height' : 'notify::width', () => this.popup.owner.relayout());
        this.ease({
            opacity: 0, [vertical ? 'height' : 'width']: 0, duration: LEAVE_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            onComplete: () => {
                this.destroy();
                done();
            },
        });
    }

    _setClone() {
        const source = this.window.get_compositor_private();
        if (!source)
            return;
        this._clone = new Clutter.Clone({source});
        this._holder.add_child(this._clone);
        this.resize();
    }

    /** The picture shows the window without the shadow around it. */
    resize() {
        const {options: o} = this.popup;
        const s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const frame = this.window.get_frame_rect(), buffer = this.window.get_buffer_rect();
        const fit = fitPreview(frame, {
            size: o.get('window-preview-size') * s, vertical: isVertical(this.popup.owner.view?.edge),
            ratio: [o.get('window-preview-aspect-ratio-x'), o.get('window-preview-aspect-ratio-y')],
            fixedX: o.get('window-preview-fixed-x'), fixedY: o.get('window-preview-fixed-y'),
        });
        this._picture.set_size(fit.width, fit.height);
        this._holder.set_position(fit.x, fit.y);
        this._holder.set_size(fit.pictureWidth, fit.pictureHeight);
        this._edge.set_position(fit.x - s, fit.y - s);
        this._edge.set_size(fit.pictureWidth + 2 * s, fit.pictureHeight + 2 * s);
        this._clone?.set_position((buffer.x - frame.x) * fit.scale, (buffer.y - frame.y) * fit.scale);
        this._clone?.set_size(buffer.width * fit.scale, buffer.height * fit.scale);
        this._header.width = fit.width;
        if (this._close.get_parent() === this._picture && this._close.get_stage()) {
            const [, size] = this._close.get_preferred_width(-1);
            this._close.set_position(this._closeAtStart ? fit.x + 4 * s : fit.x + fit.pictureWidth - size - 4 * s, fit.y + 4 * s);
        }
        this._box.style = `padding: ${o.get('window-preview-padding')}px;`;
    }

    _onHover() {
        this._close[this.hover ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('shown');
        if (this.hover)
            this.popup.requestPeek(this.window);
        else
            this.popup.owner.peek.cancel();
    }
});

const Popup = GObject.registerClass(class EverbarPreviews extends St.Widget {
    _init(owner) {
        super._init({name: 'everbarPreviews', reactive: true, track_hover: true, visible: false});
        this.owner = owner;
        this.options = owner.options;
        // Themes know this shape: a box called `menu`, with the look of GNOME's menus.
        this.menu = new St.Widget({
            style_class: 'popup-menu-content everbar-preview-menu', layout_manager: new Clutter.BinLayout(), x_expand: true,
            y_expand: true,
        });
        this.list = new St.BoxLayout({style_class: 'everbar-preview-list'});
        this.scroll = new St.ScrollView({
            style_class: 'everbar-preview-scroll', child: this.list, enable_mouse_scrolling: false, overlay_scrollbars: true,
        });
        this.menu.add_child(this.scroll);
        this.add_child(this.menu);
        this.connect('scroll-event', (_a, event) => {
            const step = stepOf(event);
            const a = isVertical(owner.view?.edge) ? this.scroll.vadjustment : this.scroll.hadjustment;
            if (step)
                a.ease(Math.max(a.lower, Math.min(a.upper - a.page_size, a.value + step * a.page_size / 3)),
                    {duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            return Clutter.EVENT_STOP;
        });
    }

    requestPeek(window) {
        this.owner.peek.request(window);
    }

    vfunc_allocate(box) {
        this.set_allocation(box);
        allocateWithGuests(this, this.menu, new Clutter.ActorBox({x1: 0, y1: 0, x2: box.x2 - box.x1, y2: box.y2 - box.y1}));
    }

    vfunc_get_preferred_width(forHeight) {
        return this.menu.get_preferred_width(forHeight);
    }

    vfunc_get_preferred_height(forWidth) {
        return this.menu.get_preferred_height(forWidth);
    }
});

export class Previews {
    constructor(bar) {
        this.bar = bar;
        this.options = bar.options;
        this.scope = new Scope();
        this.button = null;         // the button whose windows are showing
        this._resting = null;       // the button under the pointer
        this._clicked = null;       // the button that was just clicked: no pictures until the pointer comes back
        this.popup = new Popup(this);
        this.peek = new Peek(this);
        Main.layoutManager.addChrome(this.popup);
        this.popup.connect('notify::hover', () => this._leaveOrStay());
        this.relayout = this.scope.beforeRedraw(() => this._relayout());
        this.scope.connect(Main.overview, 'showing', () => this.close(true));
        this.scope.connect(global.display, 'in-fullscreen-changed', () => this.close(true));
        this.scope.connect(Main.layoutManager, 'system-modal-opened', () => this.close(true));
    }

    get view() {
        return this.button?.view ?? null;
    }

    isOpenOn(view) {
        return this.button !== null && this.view === view;
    }

    // ---- the pointer ------------------------------------------------------

    hover(button) {
        const o = this.options;
        this._open = this.scope.cancel(this._open);
        this._hideTooltip();
        if (!button.hover) {
            if (this._resting === button)
                this._resting = null;
            if (this._clicked === button)
                this._clicked = null;
            this._leaveOrStay();
            return;
        }
        this._resting = button;
        this._leave = this.scope.cancel(this._leave);
        if (this._clicked === button || button._menu?.isOpen || button.taskbar._dragged || Main.overview.visible)
            return;
        const windows = o.get('show-window-previews') && button.windows.length;
        this._awaited = button;
        if (windows && this.button !== button) {
            this._open = this.scope.timeout(this.button ? SWITCH_MS : o.get('show-window-previews-timeout'), () => {
                this._open = 0;
                if (button.hover)
                    this.openFor(button);
            });
        } else if (!windows) {
            if (this.button)
                this._leaveOrStay();
            if (o.get('show-tooltip')) {
                this._open = this.scope.timeout(TOOLTIP_MS, () => {
                    this._open = 0;
                    if (button.hover)
                        this.showTooltip(button);
                });
            }
        }
    }

    _leaveOrStay() {
        if (!this.button)
            return;
        this._leave = this.scope.cancel(this._leave);
        if (this._held)
            return;
        this._leave = this.scope.timeout(this.options.get('leave-timeout'), () => {
            this._leave = 0;
            if (!this._held)
                this.close();
        });
    }

    /** Something keeps the pictures open: the pointer, a window's menu, a file being dragged, the number keys. */
    get _held() {
        return this.popup.hover || this._resting === this.button || this._windowMenu ||
            this.bar.fileDrag?.active || this.highlighted;
    }

    // ---- a window's own menu ----------------------------------------------

    /** GNOME's window menu; the pictures stay while it is open. */
    windowMenu(preview, x, y) {
        const {window} = preview;
        const manager = Main.wm._windowMenuManager;
        this.peek.end();
        manager.showWindowMenuForWindow(window, 0, {x, y, width: 0, height: 0});
        const menu = manager._manager.activeMenu;
        if (!menu)
            return;
        const here = global.workspace_manager.get_active_workspace();
        if (!window.located_on_workspace(here)) {
            const item = new PopupMenu.PopupMenuItem(_('Move to Current Workspace'));
            item.connect('activate', () => window.change_workspace(global.workspace_manager.get_active_workspace()));
            menu.addMenuItem(item, 0);
            menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem(), 1);
        }
        this._windowMenu = menu;
        menu.connect('open-state-changed', (_m, open) => {
            if (open || this._windowMenu !== menu)
                return;
            this._windowMenu = null;
            this._leaveOrStay();
        });
    }

    /** Numbers on the pictures when an app's windows are on several workspaces. */
    showWorkspaces() {
        const {_previews: all} = this;
        const places = new Set(all.filter(p => !p.window.is_on_all_workspaces()).map(p => p.window.get_workspace()));
        for (const p of all)
            p.showWorkspace(places.size > 1);
    }

    get _previews() {
        return this.popup.list.get_children().filter(p => !p.leaving);
    }

    /** Marks one window's picture, for the number keys. null: none. */
    highlight(window) {
        this.highlighted = window;
        for (const p of this._previews) {
            p[p.window === window ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('chosen');
            if (p.window === window)
                this._reveal(p);
        }
    }

    // A picture outside the pop-up's window comes into view.
    _reveal(preview) {
        const {scroll} = this.popup;
        const vertical = isVertical(this.view.edge);
        const a = vertical ? scroll.vadjustment : scroll.hadjustment;
        const box = preview.get_allocation_box();
        const [from, to] = vertical ? [box.y1, box.y2] : [box.x1, box.x2];
        const target = from < a.value ? from : to > a.value + a.page_size ? to - a.page_size : a.value;
        if (target !== a.value)
            a.ease(target, {duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    /** A click on a button: its pictures go away and stay away until the pointer comes back. */
    clicked(button) {
        this._clicked = button.hover ? button : null;
        this._open = this.scope.cancel(this._open);
        this._hideTooltip();
        if (this.button === button)
            this.close(this.options.get('window-preview-hide-immediate-click'));
    }

    toggleFor(button) {
        if (this.button === button) {
            this.clicked(button);
            return;
        }
        this.openFor(button);
    }

    // ---- open, move, close ------------------------------------------------

    openFor(button) {
        if (!button.windows.length)
            return;
        this._open = this.scope.cancel(this._open);
        this._hideTooltip();
        const moving = this.button !== null && this.view === button.view;
        const from = moving ? this._target : null;
        this._disconnectButton();
        this.button = button;
        this._goneId = button.connect('destroy', () => this.close(true));
        this._barId = this.view.panel.connect('notify::allocation', () => this.relayout());
        this._fill();
        this.popup.show();
        this.popup.get_parent()?.set_child_below_sibling(this.popup, Main.layoutManager.panelBox);
        this._relayout(from);
        if (!moving)
            this._comeIn();
        button.view.hiding.menuChanged();
    }

    _fill() {
        const {list} = this.popup;
        list.destroy_all_children();
        list.orientation = isVertical(this.view.edge) ? Clutter.Orientation.VERTICAL : Clutter.Orientation.HORIZONTAL;
        for (const window of this.button.windows)
            list.add_child(new Preview(this.popup, window, this.button.app));
        this.showWorkspaces();
        const o = this.options;
        const opacity = o.get('preview-use-custom-opacity') ? o.get('preview-custom-opacity') / 100 : null;
        const base = opacity === null ? null : Color.parse(o.get('trans-use-custom-bg') ? o.get('trans-bg-color') : '#18191d');
        this.popup.menu.style = base ? `background-color: ${Color.css(Color.withAlpha(base, opacity))};` : null;
    }

    /** The taskbar read its windows again: the app may have opened or closed one while its pictures are up. */
    refill() {
        if (!this.button)
            return;
        const now = this.button.leaving ? [] : this.button.windows;
        const shown = this._previews.map(p => p.window);
        if (now.length === shown.length && now.every((w, i) => shown[i] === w))
            return;
        if (!now.length) {
            this.close();
            return;
        }
        this._fill();
        this._relayout();
    }

    windowGone(preview) {
        this.peek.end(true);
        if (this._previews.length < 2) {
            this.close();
            return;
        }
        preview.leave(() => {
            this.showWorkspaces();
            this.relayout();
        });
    }

    _relayout(from = null) {
        const {view, popup, button} = this;
        if (!view || !button.get_stage())
            return;
        for (const p of this._previews)
            p.resize();
        // Some scripts are taller than others; the pictures still start on one line.
        const headers = this._previews.map(p => p._header).filter(h => h.visible);
        headers.forEach(h => (h.height = -1));
        const tallest = Math.max(0, ...headers.map(h => h.get_preferred_height(-1)[1]));
        headers.forEach(h => (h.height = tallest));
        const s = view.scale;
        const vertical = isVertical(view.edge);
        const area = Main.layoutManager.getWorkAreaForMonitor(view.screen.index);
        const over = (natural, room) => natural > room;
        popup.scroll.set_policy(St.PolicyType.NEVER, St.PolicyType.NEVER);
        const room = {width: area.width - 2 * GAP * s, height: area.height - 2 * GAP * s};
        const natural = {width: popup.menu.get_preferred_width(-1)[1], height: popup.menu.get_preferred_height(-1)[1]};
        popup.scroll.set_policy(
            !vertical && over(natural.width, room.width) ? St.PolicyType.EXTERNAL : St.PolicyType.NEVER,
            vertical && over(natural.height, room.height) ? St.PolicyType.EXTERNAL : St.PolicyType.NEVER);
        const overflows = vertical ? over(natural.height, room.height) : over(natural.width, room.width);
        popup.scroll[overflows ? 'add_style_class_name' : 'remove_style_class_name']('overflows');
        const width = Math.min(natural.width, room.width), height = Math.min(natural.height, room.height);
        const r = button.iconRect;
        const place = placePopup(view.edge, view.rect, r, width, height, area, GAP * s);
        this._target = {...place, width, height};
        popup.set_position(place.x, place.y);
        popup.set_size(width, height);
        if (from && animated()) {
            popup.remove_all_transitions();
            popup.opacity = 255;
            popup.translation_x = from.x + from.width / 2 - place.x - width / 2;
            popup.translation_y = from.y + from.height / 2 - place.y - height / 2;
            popup.ease({translation_x: 0, translation_y: 0, duration: 180, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
    }

    get _slide() {
        const far = SLIDE * this.view.scale;
        return {TOP: [0, -far], BOTTOM: [0, far], LEFT: [-far, 0], RIGHT: [far, 0]}[this.view.edge];
    }

    _comeIn() {
        const {popup} = this;
        popup.remove_all_transitions();
        const [x, y] = this._slide;
        const duration = animated() ? this.options.get('window-preview-animation-time') : 0;
        popup.set({opacity: 0, translation_x: x, translation_y: y});
        popup.ease({opacity: 255, translation_x: 0, translation_y: 0, duration, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    }

    close(now = false) {
        this._open = this.scope.cancel(this._open);
        this._leave = this.scope.cancel(this._leave);
        this._hideTooltip();
        this.peek.end(now);
        this.highlighted = null;
        this._windowMenu = null;
        if (!this.button)
            return;
        const {view, popup} = this;
        const [x, y] = this._slide;
        this._disconnectButton();
        this.button = null;
        const done = () => {
            popup.hide();
            popup.list.destroy_all_children();
        };
        popup.remove_all_transitions();
        if (now || !animated())
            done();
        else
            popup.ease({
                opacity: 0, translation_x: x, translation_y: y, mode: Clutter.AnimationMode.EASE_IN_QUAD,
                duration: Math.round(this.options.get('window-preview-animation-time') * 0.6), onComplete: done,
            });
        view.hiding?.menuChanged();
    }

    _disconnectButton() {
        if (this._goneId) {
            this.button.disconnect(this._goneId);
            this.view.panel.disconnect(this._barId);
        }
        this._goneId = this._barId = 0;
    }

    /** The button goes away. */
    forget(button) {
        if (this._resting === button)
            this._resting = null;
        if (this._clicked === button)
            this._clicked = null;
        if (this._awaited === button)
            this._open = this.scope.cancel(this._open);
        if (this.button === button)
            this.close(true);
        if (this._tagged === button)
            this._hideTooltip();
    }

    // ---- the name tag -----------------------------------------------------

    /** For a button of the bar that isn't an app: its name after a moment. */
    hoverTooltip(button, text) {
        this._open = this.scope.cancel(this._open);
        this.hideTooltip(button);
        if (!button.hover || !this.options.get('show-tooltip') || Main.overview.visible)
            return;
        this._awaited = button;
        this._open = this.scope.timeout(TOOLTIP_MS, () => {
            this._open = 0;
            if (button.hover && button.mapped)
                this.showTooltip(button, text);
        });
    }

    hideTooltip(button) {
        if (this._tagged === button)
            this._hideTooltip();
        if (this._awaited === button)
            this._open = this.scope.cancel(this._open);
    }

    showTooltip(button, text = oneLine(button.window?.title) || button.app.get_name()) {
        this._hideTooltip();
        const {view} = button;
        const tag = new St.Label({style_class: 'dash-label everbar-tooltip', text, opacity: 0});
        Main.layoutManager.addChrome(tag);
        const [, width] = tag.get_preferred_width(-1), [, height] = tag.get_preferred_height(-1);
        const at = placePopup(view.edge, view.rect, button.iconRect, width, height, view.monitor, GAP * view.scale);
        tag.set_position(at.x, at.y);
        tag.ease({opacity: 255, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        this._tooltip = tag;
        this._tagged = button;
    }

    _hideTooltip() {
        this._tooltip?.destroy();
        this._tooltip = null;
        this._tagged = null;
    }

    pointerOn() {
        const [x, y] = global.get_pointer();
        return this._target ? contains(this._target, x, y) : false;
    }

    destroy() {
        this.close(true);
        this.scope.dispose();
        this.peek.destroy();
        this.popup.destroy();
    }
}
