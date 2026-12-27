// SPDX-License-Identifier: GPL-2.0-or-later
// One button of the taskbar: an app, or one of its windows.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Mtk from 'gi://Mtk';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as AppDisplay from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import * as Color from './color.js';
import {iconColor} from './iconColor.js';
import {MarksArea} from './marksArea.js';
import {TaskMenu} from './menus.js';
import {setClass} from './styleClass.js';
import {fontSize, oneLine} from './text.js';

const GROW_MS = 200;
export const SIDES = {TOP: St.Side.TOP, BOTTOM: St.Side.BOTTOM, LEFT: St.Side.LEFT, RIGHT: St.Side.RIGHT};

// As wide as its text, up to the width a person chose, and less when the bar is full: then every title gives way
// a little, down to the icon alone.
const LEAST_TITLE = 26;

// Windows that ask for attention and have been in front since. Some X11 apps go on asking until they are used.
const answered = new WeakSet();

function isWaiting(window, focus) {
    if (!window.demands_attention && !window.urgent) {
        answered.delete(window);
        return false;
    }
    if (window === focus)
        answered.add(window);
    return !answered.has(window);
}

function setMargins(actor, side, end, scale) {
    side = Math.round(side * scale);
    end = Math.round(end * scale);
    actor.set({margin_left: side, margin_right: side, margin_top: end, margin_bottom: end});
}

const Title = GObject.registerClass(class EverbarTitle extends St.Label {
    setWidth(width, fixed) {
        this._most = width;
        this._fixed = fixed;
        this.queue_relayout();
    }

    vfunc_get_preferred_width(forHeight) {
        const [, natural] = super.vfunc_get_preferred_width(forHeight);
        return [0, this._fixed ? this._most : Math.min(this._most, natural)];
    }

    vfunc_allocate(box) {
        super.vfunc_allocate(box);
        // One letter and three dots say nothing.
        const s = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const width = box.x2 - box.x1;
        const isShort = width < LEAST_TITLE * s;
        this.clutter_text.opacity = isShort ? 0 : 255;
        const mirrored = this.get_text_direction() === Clutter.TextDirection.RTL;
        this.onEmpty(isShort ? (mirrored ? -1 : 1) * width / 2 : 0);
    }
});

export const TaskButton = GObject.registerClass(class EverbarTask extends AppDisplay.AppIcon {
    /** entry: {key, app, window|null, launcher} */
    _init(taskbar, entry) {
        const {view} = taskbar;
        super._init(entry.app, {
            setSizeManually: true, showLabel: false, expandTitleOnHover: false,
            isDraggable: !view.options.get('taskbar-locked'),
            popupMenuSide: SIDES[view.edge],
        });
        this.taskbar = taskbar;
        this.view = view;
        this.options = view.options;
        this.key = entry.key;
        this.window = entry.window;
        this.launcher = entry.launcher;
        this.windows = [];
        this.scope = new Scope();
        this._grow = 1;
        this._classes = new Map();
        this.focused = false;

        // Not the look of the app grid: that is for tiles with a name under them.
        this.style_class = 'everbar-task';
        this.icon.remove_style_class_name('overview-icon');
        this.icon.add_style_class_name('everbar-icon');
        this.accessible_name = this.app.get_name();
        this.set({x_expand: false, y_expand: true, track_hover: true});
        this._build();
        this._gone = this.connect('destroy', () => this._end());
        this.configure();
    }

    _build() {
        this.set_child(null);
        // Only the ground behind the icon changes its colour. With the icon inside it, GNOME would look up the
        // style of everything on the button again each time. The two around the icon are plain actors, without one.
        this._container = new Clutter.Actor({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
        this._tile = new St.Widget({style_class: 'everbar-tile', x_expand: true, y_expand: true});
        this._container.add_child(this._tile);
        this._content = new Clutter.Actor({layout_manager: new Clutter.BoxLayout(), x_expand: true, y_expand: true});
        this._iconContainer.set({x_expand: false, y_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this.icon.y_align = Clutter.ActorAlign.CENTER;
        this._content.add_child(this._iconContainer);
        this._marks = new MarksArea(this.options);
        this._container.add_child(this._content);
        this._container.add_child(this._marks);
        this.set_child(this._container);
    }

    // AppIcon shows GNOME's own dot; the marks take its place.
    _updateRunningStyle() {
        this._dot?.hide();
    }

    // ---- look -------------------------------------------------------------

    configure() {
        const {options: o, view} = this;
        const {vertical} = view;
        const size = view.size - 2 * o.get('panel-top-bottom-padding');
        this.iconSize = Math.max(12, size - 2 * o.get('appicon-padding'));
        // The tile stands a little away from the bar's edges; the whole height of the bar takes clicks.
        const inset = size >= 40 ? 3 : size >= 28 ? 2 : 1;
        const tile = size - 2 * inset;
        const gap = inset + o.get('appicon-margin') / 2;
        setMargins(this._container, vertical ? inset : gap, vertical ? gap : inset, view.scale);
        this._pad = Math.max(0, (tile - this.iconSize) / 2);
        // On a wide bar at the side the icons stand in one column, with the titles beside them.
        const wide = vertical && view.thickness > view.size;
        this._content.x_align = wide ? Clutter.ActorAlign.FILL : Clutter.ActorAlign.CENTER;
        setMargins(this._content, !vertical || wide ? this._pad : 0, vertical ? this._pad : 0, view.scale);
        this._marks.iconLength = tile * view.scale;
        this.icon.setIconSize(this.iconSize);
        this._styleIcon();
        this._popupMenuSide = SIDES[view.edge];
        this._setTitle();
        this.restyle();
        this._marks.restyle();
        this.queue_relayout();
    }

    _createIcon(size) {
        const icon = super._createIcon(size);
        if (this.options)
            this._styleIcon(icon);
        return icon;
    }

    _styleIcon(icon = this.icon.icon) {
        if (!icon)
            return;
        const style = this.options.get('appicon-style');
        icon.style = style === 'SYMBOLIC' ? '-st-icon-style: symbolic;' : null;
        icon.remove_effect_by_name('grey');
        if (style === 'GRAYSCALE')
            icon.add_effect_with_name('grey', new Clutter.DesaturateEffect({factor: 1}));
    }

    get _wantsTitle() {
        return Boolean(this.window) && this.options.titleWidth > 0;
    }

    _setTitle() {
        const o = this.options;
        if (!this._wantsTitle) {
            this._title?.destroy();
            this._title = null;
            this._center(0);
            return;
        }
        if (!this._title) {
            this._title = new Title({style_class: 'everbar-title', y_align: Clutter.ActorAlign.CENTER, x_expand: true});
            this._title.onEmpty = by => this._center(by);
            this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            this._content.add_child(this._title);
            this.scope.connect(this.window, 'notify::title', () => this._updateTitle(),
                'notify::minimized', () => this._updateTitle());
        }
        this._updateTitle();
        this._title.setWidth(o.titleWidth * this.view.scale,
            o.get('group-apps-use-fixed-width') || this.view.vertical);
    }

    // On a bar too full for titles the icon goes to the middle, its marks with it.
    _center(by) {
        this._content.translation_x = by;
        this._marks.setCentered(by !== 0);
    }

    _updateTitle() {
        if (!this._title)
            return;
        const o = this.options;
        this._title.text = oneLine(this.window.title) || this.app.get_name();
        const color = this.window.minimized && o.get('group-apps-label-font-color-minimized') || o.get('group-apps-label-font-color');
        const weight = o.get('group-apps-label-font-weight');
        this._title.style = [
            fontSize(o.get('group-apps-label-font-size')),
            weight === 'inherit' ? '' : `font-weight: ${weight}`,
            Color.safe(color) && `color: ${Color.safe(color)}`,
        ].filter(Boolean).join('; ');
        setClass(this._title, 'minimized', this.window.minimized);
    }

    /** Colours somebody chose go on top of the theme's; everything else is the stylesheet's. */
    restyle() {
        const o = this.options;
        const set = key => o.isChosen(key);
        const css = [];
        this._state = this._stateNow();
        if (set('highlight-appicon-hover-border-radius'))
            css.push(`border-radius: ${o.get('highlight-appicon-hover-border-radius')}px`);
        const hovering = this.hover || this.has_key_focus();
        let color = '';
        if (o.get('highlight-appicon-hover') && !this.taskbar.glides) {
            if (this.pressed && set('highlight-appicon-pressed-background-color'))
                color = Color.safe(o.get('highlight-appicon-pressed-background-color'));
            else if (hovering && !this.pressed && set('highlight-appicon-hover-background-color'))
                color = Color.safe(o.get('highlight-appicon-hover-background-color'));
        }
        if (!color && this.focused && o.get('focus-highlight')) {
            const base = o.get('focus-highlight-dominant') ? iconColor(this.app)
                : set('focus-highlight-color') || set('focus-highlight-opacity')
                    ? Color.parse(o.get('focus-highlight-color')) : null;
            if (base && !hovering)
                color = Color.css(Color.withAlpha(base, o.get('focus-highlight-opacity') / 100));
        }
        if (color)
            css.push(`background-color: ${color}`);
        const style = css.join('; ');
        if (style !== this._css) {
            this._css = style;
            this._tile.set_style(style || null);
        }
        this.setClass('focused', this.focused && o.get('focus-highlight'));
    }

    // What restyle() depends on besides the settings.
    _stateNow() {
        return (this.hover ? 1 : 0) | (this.has_key_focus() ? 2 : 0) | (this.pressed ? 4 : 0) | (this.focused ? 8 : 0);
    }

    /**
     * focused, urgent, running, pinned: on the ground too, for the same reason. Only this file and the taskbar set
     * them, so asking for one again costs nothing.
     */
    setClass(name, on) {
        on = Boolean(on);
        if ((this._classes.get(name) ?? false) === on)
            return;
        this._classes.set(name, on);
        setClass(this._tile, name, on);
    }

    vfunc_style_changed() {
        super.vfunc_style_changed();
        // Pressed, hovered: only a colour set by hand needs a look.
        if (this.options && this._state !== this._stateNow())
            this.restyle();
    }

    // ---- state ------------------------------------------------------------

    /** windows: the ones this button stands for. */
    setWindows(windows) {
        this.windows = windows;
        this.setClass('running', windows.length > 0);
        this.updateFocus();
        this.taskbar.queueIconPlaces();
    }

    /** The app itself asks for attention, over D-Bus (badges.js). */
    setAsking(asking) {
        if (asking && !this._asking) {
            this.wiggle();
            this.view.hiding?.notified();
        }
        this._asking = asking;
        this._showUrgent();
    }

    _updateUrgent(focus) {
        const urgent = this.windows.filter(w => isWaiting(w, focus)).length > 0;
        if (urgent && !this.urgent) {
            this.view.hiding?.notified();
            this.wiggle();
        }
        this.urgent = urgent;
        this._showUrgent();
    }

    _showUrgent() {
        this.setClass('urgent', this.urgent || this._asking);
    }

    updateFocus() {
        const focus = this.view.bar.apps.focusWindow;
        this._updateUrgent(focus);
        const focused = !this.launcher && (this.window
            ? this.windows.includes(focus)
            : this.windows.length > 0 && this.view.bar.apps.focusedApp === this.app &&
                (!this.taskbar.ownScreen || !focus || this.windows.includes(focus)));
        const changed = focused !== this.focused;
        this.focused = focused;
        const o = this.options;
        const underline = !this.window || focused || o.get('group-apps-underline-unfocused');
        const count = this.launcher || !underline ? 0 : this.window ? Math.min(1, this.windows.length) : this.windows.length;
        this._marks.show_(count, focused, o.get('dot-color-dominant') ? iconColor(this.app) : null);
        if (changed)
            this.restyle();
    }

    /** What GNOME's minimise animation flies to. */
    placeWindows(rect) {
        for (const w of this.windows)
            w.set_icon_geometry(rect);
    }

    get iconRect() {
        const [x, y] = this._container.get_transformed_position();
        const [width, height] = this._container.get_transformed_size();
        return new Mtk.Rectangle({x: Math.round(x), y: Math.round(y), width: Math.round(width), height: Math.round(height)});
    }

    // ---- coming and going -------------------------------------------------

    vfunc_get_preferred_width(forHeight) {
        const [min, natural] = super.vfunc_get_preferred_width(forHeight);
        return this.view?.vertical || this._grow === 1 ? [min, natural] : [min * this._grow, natural * this._grow];
    }

    vfunc_get_preferred_height(forWidth) {
        const [min, natural] = super.vfunc_get_preferred_height(forWidth);
        return !this.view?.vertical || this._grow === 1 ? [min, natural] : [min * this._grow, natural * this._grow];
    }

    _animateGrow(from, to, done) {
        this._growing ??= new St.Adjustment({actor: this, lower: 0, upper: 1, value: from});
        const a = this._growing;
        a.remove_transition('value');
        if (!this._growId) {
            this._growId = a.connect('notify::value', () => {
                this._grow = a.value;
                this.opacity = Math.round(255 * a.value);
                this._container.set_pivot_point(0.5, 0.5);
                this._container.set_scale(0.6 + 0.4 * a.value, 0.6 + 0.4 * a.value);
                this.queue_relayout();
            });
        }
        a.value = from;
        a.ease(to, {duration: GROW_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC, onStopped: () => {
            const {taskbar} = this;
            done?.();
            // The buttons after this one have moved.
            taskbar.queueIconPlaces();
        }});
    }

    appear() {
        this._animateGrow(0.001, 1);
    }

    leave() {
        this.leaving = true;
        this.taskbar.buttonsChanged();
        this.reactive = false;
        this._animateGrow(this._grow, 0.001, () => this.destroy());
    }

    // ---- clicks -----------------------------------------------------------

    vfunc_clicked(button) {
        const event = Clutter.get_current_event();
        this.taskbar.click(this, button, event ? event.get_state() : 0);
    }

    // GNOME's own way in (the keyboard, the app grid).
    activate(button) {
        this.taskbar.click(this, button ?? 1, 0);
    }

    popupMenu() {
        this.view.bar.previews.close(true);
        this._menu ??= new TaskMenu(this, this._menuManager);
        this._menu.openFor(this);
        this.emit('menu-state-changed', true);
        return false;
    }

    animateLaunch() {
        if (!this.options.get('animate-window-launch') || !St.Settings.get().enable_animations)
            return;
        const target = this._iconContainer;
        const lift = {TOP: [0, 1], BOTTOM: [0, -1], LEFT: [1, 0], RIGHT: [-1, 0]}[this.view.edge];
        const far = Math.round(this.iconSize * this.view.scale / 5);
        target.remove_all_transitions();
        target.ease({
            translation_x: lift[0] * far, translation_y: lift[1] * far, duration: 140,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => target.ease({
                translation_x: 0, translation_y: 0, duration: 420, mode: Clutter.AnimationMode.EASE_OUT_BOUNCE,
            }),
        });
    }

    /** The icon shakes its head: something in this app wants attention. */
    wiggle() {
        if (!this.mapped || !St.Settings.get().enable_animations)
            return;
        const target = this._iconContainer;
        target.set_pivot_point(0.5, 0.5);
        const turn = ([angle, ...rest]) => target.ease({
            rotation_angle_z: angle, duration: 90, mode: Clutter.AnimationMode.EASE_IN_OUT_QUAD,
            onComplete: () => rest.length && turn(rest),
        });
        turn([12, -12, 10, -10, 6, -6, 0]);
    }

    // ---- dragging ---------------------------------------------------------

    getDragActor() {
        return this.app.create_icon_texture(this.iconSize);
    }

    _onDragBegin() {
        this.view.bar.previews.close(true);
        super._onDragBegin();
    }

    _onDragEnd() {
        super._onDragEnd();
        this.taskbar.dragEnded();
    }

    // The taskbar decides where a dragged icon goes, not the icon under it.
    handleDragOver() {
        return DND.DragMotionResult.CONTINUE;
    }

    acceptDrop() {
        return false;
    }

    // ---- the end ----------------------------------------------------------

    _end() {
        this.view.bar.previews.forget(this);
        this.scope.dispose();
        this._menu?.destroy();
        this._menu = null;
    }
});
