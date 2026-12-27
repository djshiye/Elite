// SPDX-License-Identifier: GPL-2.0-or-later
// The row of apps on one bar.
//
// This actor is also what other extensions get in `global.dashToPanel.panels` (see compat.js): Everglass puts its
// gliding highlight in it, Spawn asks it for the bar and its hiding.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import St from 'gi://St';
import * as AppDisplay from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {allocateWithGuests} from './guests.js';
import {HoverAnimation} from './hoverAnimation.js';
import {dropResult, taskList} from './items.js';
import {setClass} from './styleClass.js';
import {TaskButton} from './task.js';

const HORIZONTAL = Clutter.Orientation.HORIZONTAL, VERTICAL = Clutter.Orientation.VERTICAL;

const LIST_KEYS = [
    'show-favorites', 'show-favorites-all-monitors', 'show-running-apps', 'group-apps', 'show-window-titles', 'group-apps-use-launchers',
    'isolate-workspaces', 'isolate-monitors', 'isolate-monitors-with-single-panel',
];
const BUTTON_KEYS = [
    'appicon-margin', 'appicon-padding', 'appicon-style', 'show-window-titles', 'group-apps-use-fixed-width', 'group-apps-label-max-width',
    'group-apps-label-font-size', 'group-apps-label-font-weight', 'group-apps-label-font-color',
    'group-apps-label-font-color-minimized', 'panel-top-bottom-padding',
    'dot-position', 'dot-style-focused', 'dot-style-unfocused', 'dot-size', 'dot-color-override', 'dot-color-dominant',
    'dot-color-unfocused-different', 'group-apps-underline-unfocused',
    ...[1, 2, 3, 4].flatMap(n => [`dot-color-${n}`, `dot-color-unfocused-${n}`]),
    'focus-highlight', 'focus-highlight-dominant', 'focus-highlight-color', 'focus-highlight-opacity',
    'highlight-appicon-hover', 'highlight-appicon-hover-background-color',
    'highlight-appicon-pressed-background-color', 'highlight-appicon-hover-border-radius',
];

export const Taskbar = GObject.registerClass(class EverbarTaskbar extends St.Widget {
    _init(view) {
        super._init({name: 'everbarTaskbar', style_class: 'everbar-taskbar', layout_manager: new Clutter.BinLayout()});
        this.view = view;
        this.options = view.options;
        this.scope = new Scope();
        this.glides = false;        // Everglass draws the highlight under the pointer
        this._delegate = this;

        this._box = new St.BoxLayout({name: 'everbarTasks', clip_to_view: false});
        this._scroll = new St.ScrollView({
            style_class: 'everbar-scroll', child: this._box, x_expand: true, y_expand: true,
            enable_mouse_scrolling: false, overlay_scrollbars: true,
        });
        this.add_child(this._scroll);
        this.scope.connect(this._box, 'child-added', () => this.buttonsChanged(), 'child-removed', () => this.buttonsChanged());

        const {bar} = view;
        this._sync = this.scope.beforeRedraw(() => this._reconcile());
        this.queueIconPlaces = this.scope.beforeRedraw(() => this._placeIcons());
        bar.apps.onChanged(this.scope, () => this._reconcile());
        bar.apps.onFocus(this.scope, () => {
            for (const b of this.buttons)
                b.updateFocus();
        });
        bar.badges.onChanged(this.scope, () => this._updateBadges());
        this.options.watch(this.scope, LIST_KEYS, this._sync);
        this.options.watch(this.scope, BUTTON_KEYS, this.scope.beforeRedraw(() => this.configure()));
        this.options.watch(this.scope, ['taskbar-locked'], () => this._rebuild());

        this.scope.connect(Main.overview,
            'item-drag-begin', () => this._setDragging(true),
            'item-drag-end', () => this._setDragging(false), 'item-drag-cancelled', () => this._setDragging(false));
        this.scope.connect(this,
            'child-added', (_a, child) => this._setGlides(child, true),
            'child-removed', (_a, child) => this._setGlides(child, false));
        for (const adjustment of [this._scroll.hadjustment, this._scroll.vadjustment])
            this.scope.connect(adjustment, 'changed', () => this._updateOverflow());
        this.hoverAnimation = new HoverAnimation(this);
        this.connect('destroy', () => {
            this.hoverAnimation.destroy();
            this.scope.dispose();
        });
        this._first = true;
    }

    // ---- what others read -------------------------------------------------

    /** The buttons in their order, without those on their way out. Not to be changed by whoever reads it. */
    get buttons() {
        this._buttons ??= this._box.get_children().filter(b => b instanceof TaskButton && !b.leaving);
        return this._buttons;
    }

    /** One came, went or moved. */
    buttonsChanged() {
        this._buttons = null;
    }

    // Puts a button (or the gap) in front of `next`, or at the end.
    _putBefore(child, next) {
        if (next)
            this._box.set_child_below_sibling(child, next);
        else
            this._box.set_child_above_sibling(child, null);
        this.buttonsChanged();
    }

    get panel() {
        return this.view.panel;
    }

    get panelBox() {
        return this.view.panelBox;
    }

    get monitor() {
        return this.view.monitor;
    }

    get isPrimary() {
        return this.view.isPrimary;
    }

    get statusArea() {
        return this.view.panel.statusArea;
    }

    get intellihide() {
        return this.view.hiding;
    }

    get taskbar() {
        return this;
    }

    _getAppIcons() {
        return [...this.buttons];
    }

    vfunc_allocate(box) {
        this.set_allocation(box);
        allocateWithGuests(this, this._scroll, this.get_theme_node().get_content_box(box));
    }

    // ---- setup ------------------------------------------------------------

    configure() {
        const {vertical} = this.view;
        this._box.orientation = vertical ? VERTICAL : HORIZONTAL;
        this._scroll.set_policy(vertical ? St.PolicyType.NEVER : St.PolicyType.EXTERNAL,
            vertical ? St.PolicyType.EXTERNAL : St.PolicyType.NEVER);
        for (const [name, key] of [['hover-on', 'highlight-appicon-hover'], ['focus-on', 'focus-highlight']])
            setClass(this, name, this.options.get(key));
        for (const b of this.buttons)
            b.configure();
        this._reconcile();
        for (const b of this.buttons)
            b.updateFocus();
    }

    restyle() {
        for (const b of this.buttons) {
            b.restyle();
            b._marks.restyle();
        }
    }

    _setGlides(child, on) {
        if (child.name !== 'everglass-hover-glide')
            return;
        this.glides = on;
        setClass(this, 'glides', on);
        this.restyle();
    }

    _rebuild() {
        for (const b of this.buttons)
            b.destroy();
        this._first = true;
        this._sync();
    }

    // ---- the list ---------------------------------------------------------

    get ownScreen() {
        return this.view.bar.apps.ownScreenOnly(this.view.bar.views.length);
    }

    /** The screen whose windows this taskbar shows, or -1 for all. */
    get monitorFilter() {
        return this.ownScreen ? this.view.screen.index : -1;
    }

    _reconcile() {
        if (this._dragged)
            return;     // not under the person's hand
        const {options: o} = this;
        const {apps} = this.view.bar;
        const pinned = o.get('show-favorites') && (this.view.isPrimary || o.get('show-favorites-all-monitors'));
        const {favorites, running} = apps.read(this.monitorFilter, pinned);
        const appsById = new Map([...favorites, ...running.map(r => r.app)].map(a => [a.get_id(), a]));
        const windowsById = new Map(running.map(r => [r.app.get_id(), r.windows]));
        const windowBySeq = new Map(running.flatMap(r => r.windows.map(w => [w.get_stable_sequence(), w])));

        const list = taskList(favorites.map(a => a.get_id()),
            running.map(r => ({id: r.app.get_id(), windows: r.windows.map(w => w.get_stable_sequence())})),
            {showRunning: o.get('show-running-apps'), group: o.grouped, launchers: o.get('group-apps-use-launchers')},
            apps.order);

        const have = new Map(this.buttons.map(b => [b.key, b]));
        const animate = !this._first && this.mapped && o.get('animate-app-switch') && St.Settings.get().enable_animations;
        const want = [];
        for (const item of list) {
            let button = have.get(item.key);
            // The same key, but another app object (it was installed again): a new button.
            if (button && button.app !== appsById.get(item.app)) {
                button.destroy();
                button = null;
            }
            have.delete(item.key);
            if (!button) {
                button = new TaskButton(this, {
                    key: item.key, app: appsById.get(item.app), launcher: item.launcher,
                    window: item.window === null ? null : windowBySeq.get(item.window),
                });
                button.connect('notify::hover', () => this._onHover(button));
                this._box.add_child(button);
                if (animate)
                    button.appear();
            }
            button.pinned = item.pinned;
            button.setClass('pinned', item.pinned);
            want.push([button, item]);
        }
        for (const gone of have.values()) {
            if (animate)
                gone.leave();
            else
                gone.destroy();
        }
        // Buttons on their way out keep their place among the others.
        const children = this._box.get_children().filter(c => !c.leaving);
        want.forEach(([button], i) => {
            if (children[i] === button)
                return;
            children.splice(children.indexOf(button), 1);
            children.splice(i, 0, button);
            this._putBefore(button, children[i + 1]);
        });
        for (const [button, item] of want) {
            const windows = windowsById.get(item.app) ?? [];
            button.setWindows(item.launcher ? [] : button.window ? [button.window] : windows);
        }
        this._first = false;
        this._updateBadges();
        this.view.bar.taskbarChanged(this);
    }

    _updateBadges() {
        const {badges} = this.view.bar;
        const seen = new Set();
        for (const b of this.buttons) {
            // Not grouped: one badge per app is enough.
            const first = !seen.has(b.app);
            seen.add(b.app);
            badges.show(b, first);
        }
    }

    _placeIcons() {
        if (!this.mapped)
            return;
        const own = this.view.screen.index;
        this._box.get_allocation_box();     // has GNOME lay the buttons out first, if one came or went
        for (const b of this.buttons) {
            if (!b.windows.length)
                continue;
            const rect = b.iconRect;
            for (const w of b.windows) {
                const at = w.get_monitor();
                if (at === own || !this.view.bar.views.some(v => v.screen.index === at))
                    w.set_icon_geometry(rect);
            }
        }
    }

    // ---- more apps than fit -----------------------------------------------

    get _along() {
        return this.view.vertical ? this._scroll.vadjustment : this._scroll.hadjustment;
    }

    get overflows() {
        const a = this._along;
        return a.upper - a.page_size > 1;
    }

    _updateOverflow() {
        const over = this.overflows;
        if (over === this._over)
            return;
        this._over = over;
        this._box.clip_to_view = over;
        setClass(this, 'overflows', over);
    }

    scrollBy(step) {
        const a = this._along;
        const target = Math.max(a.lower, Math.min(a.upper - a.page_size, a.value + step * a.page_size / 3));
        a.ease(target, {duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    reveal(button) {
        if (!this.overflows)
            return;
        const a = this._along;
        const box = button.get_allocation_box();
        const [from, to] = this.view.vertical ? [box.y1, box.y2] : [box.x1, box.x2];
        const room = (to - from) / 2;
        const target = from - room < a.value ? from - room : to + room > a.value + a.page_size ? to + room - a.page_size : a.value;
        a.ease(Math.max(a.lower, Math.min(a.upper - a.page_size, target)),
            {duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    // ---- pointer ----------------------------------------------------------

    _onHover(button) {
        if (button.hover)
            this.reveal(button);
        this.hoverAnimation.hover(button);
        this.view.bar.previews.hover(button);
    }

    /** What actions.js needs to know about a button. */
    taskOf(button) {
        return {
            app: button.app, window: button.window, launcher: button.launcher, view: this.view, monitor: this.monitorFilter,
            openPreview: () => this.view.bar.previews.toggleFor(button),
            closePreview: () => this.view.bar.previews.clicked(button),
            animateLaunch: () => button.animateLaunch(),
        };
    }

    click(button, mouseButton, modifiers) {
        this.view.bar.actions.click(this.taskOf(button), mouseButton, modifiers);
    }

    // ---- drag and drop ----------------------------------------------------

    // While an app is dragged, the pinned ones stand out: that is where a drop pins it.
    _setDragging(on) {
        const show = on && !this.options.get('taskbar-locked');
        setClass(this, 'dragging', show);
        if (!on)
            this._hideGap();
    }

    /**
     * What the bar itself does with something dragged over it: its empty part counts as the place next to it in the
     * row. That is where an app ends up that is dragged past the last one, or in from Show Apps.
     */
    get emptyBar() {
        const own = source => {
            const [x, y] = global.get_pointer();
            if (!(source instanceof AppDisplay.AppIcon) || !this.view.isEmptyAt(x, y))
                return null;
            const [ok, ownX, ownY] = this.transform_stage_point(x, y);
            return ok ? [ownX, ownY] : null;
        };
        return {
            handleDragOver: (source, actor) => {
                const at = own(source);
                return at ? this.handleDragOver(source, actor, ...at) : DND.DragMotionResult.CONTINUE;
            },
            acceptDrop: (source, actor) => {
                const at = own(source);
                return at !== null && this.acceptDrop(source, actor, ...at);
            },
        };
    }

    /** What dropping `source` before the button at `index` would do. */
    _dropAt(source, index) {
        const {apps} = this.view.bar;
        const own = source instanceof TaskButton;
        const id = source.app.get_id();
        const pins = this.options.get('show-favorites') && (this.view.isPrimary || this.options.get('show-favorites-all-monitors'));
        const canPin = pins && apps.canPin(source.app);
        const others = this.buttons.filter(b => b !== source && b.app !== source.app);
        const before = this.buttons.filter(b => b !== source).slice(0, index).filter(b => b.app !== source.app).length;
        const pinned = others.filter(b => b.pinned).length;
        const result = dropResult(id, own && source.pinned, others.map(b => b.app.get_id()), pinned, before, canPin);
        // From the app grid a drop always means "keep it here".
        return own || !canPin || 'pin' in result ? result : {pin: pinned};
    }

    _dropIndex(x, y) {
        const {vertical} = this.view;
        const offset = this._along.value;
        const at = (vertical ? y : x) + offset;
        const others = this.buttons.filter(b => b !== this._dragged);
        const mirrored = !vertical && this.get_text_direction() === Clutter.TextDirection.RTL;
        let index = 0;
        for (const b of others) {
            const box = b.get_allocation_box();
            const middle = vertical ? (box.y1 + box.y2) / 2 : (box.x1 + box.x2) / 2;
            if (mirrored ? at < middle : at > middle)
                index++;
        }
        return index;
    }

    handleDragOver(source, _actor, x, y) {
        const app = source.app ?? null;
        if (!app || this.options.get('taskbar-locked') || !(source instanceof AppDisplay.AppIcon))
            return DND.DragMotionResult.NO_DROP;
        const index = this._dropIndex(x, y);
        if (source instanceof TaskButton && source.taskbar === this) {
            this._dragged = source;
            // The button itself shows where it will land.
            const others = this.buttons.filter(b => b !== source);
            this._putBefore(source, others[index]);
        } else {
            this._showGap(index);
        }
        return source instanceof TaskButton ? DND.DragMotionResult.MOVE_DROP : DND.DragMotionResult.COPY_DROP;
    }

    _showGap(index) {
        if (!this._gap) {
            this._gap = new St.Widget({style_class: 'everbar-gap'});
            const size = (this.view.size - 8) * this.view.scale;
            this._gap.set_size(this.view.vertical ? -1 : size, this.view.vertical ? size : -1);
            this._gapMonitor = {dragMotion: event => {
                if (!this.contains(event.targetActor) && !this.view.isEmptyAt(event.x, event.y))
                    this._hideGap();
                return DND.DragMotionResult.CONTINUE;
            }};
            DND.addDragMonitor(this._gapMonitor);
            this._box.add_child(this._gap);
        }
        this._putBefore(this._gap, this.buttons[index]);
    }

    _hideGap() {
        if (!this._gap)
            return;
        DND.removeDragMonitor(this._gapMonitor);
        this._gap.destroy();
        this._gap = null;
    }

    acceptDrop(source, _actor, x, y) {
        if (!source.app || this.options.get('taskbar-locked'))
            return false;
        const result = this._dropAt(source, this._dropIndex(x, y));
        this._hideGap();
        const {apps} = this.view.bar;
        const id = source.app.get_id();
        this._dragged = null;
        if ('pin' in result) {
            apps.pinAt(id, result.pin);
        } else {
            apps.reorder(result.order);
            if (result.unpin)
                apps.unpin(id);
        }
        this._sync();
        return true;
    }

    dragEnded() {
        this._dragged = null;
        this._hideGap();
        this._sync();
    }
});
