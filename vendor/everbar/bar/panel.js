// SPDX-License-Identifier: GPL-2.0-or-later
// One bar on one screen. The main bar is GNOME's own top bar, moved and laid out anew, so the clock,
// the system menu and every icon other extensions add to it stay the real ones. The bars on the other
// screens are ours.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import St from 'gi://St';
import * as CtrlAltTab from 'resource:///org/gnome/shell/ui/ctrlAltTab.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {Scope} from '../shared/scope.js';
import * as Model from '../shared/model.js';
import {arrange, isVertical, placeBar} from './layout.js';
import {BarStyle} from './style.js';
import {DesktopButton} from './desktopButton.js';
import {Hiding} from './hiding.js';
import {MirrorButton} from './mirror.js';
import {ShowApps} from './showApps.js';
import {Taskbar} from './taskbar.js';
import {TrayStyle} from './tray.js';
import {VerticalClock} from './verticalClock.js';
import {barMenu} from './menus.js';
import {scrollBar} from './scroll.js';

const VERTICAL = Clutter.Orientation.VERTICAL, HORIZONTAL = Clutter.Orientation.HORIZONTAL;
const BOXES = {leftBox: '_leftBox', centerBox: '_centerBox', rightBox: '_rightBox'};
// Things on the bar that are GNOME's, by their name in statusArea.
const ROLES = {activitiesButton: 'activities', dateMenu: 'dateMenu', systemMenu: 'quickSettings'};

export const LAYOUT_KEYS = [
    'panel-position', 'panel-positions', 'panel-size', 'panel-sizes', 'panel-lengths', 'panel-anchors',
    'panel-element-positions', 'panel-top-bottom-margins', 'panel-side-margins', 'panel-top-bottom-padding',
    'panel-side-padding', 'show-window-titles', 'group-apps-label-max-width',
];

/** The bar on a screen that isn't GNOME's main one: built like GNOME's, so extensions can add icons to it. */
const SidePanel = GObject.registerClass(class EverbarPanel extends St.Widget {
    _init(view) {
        super._init({name: 'panel', reactive: true});
        this.view = view;
        this.statusArea = {};
        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this._leftBox = new St.BoxLayout({name: 'panelLeft'});
        this._centerBox = new St.BoxLayout({name: 'panelCenter'});
        this._rightBox = new St.BoxLayout({name: 'panelRight'});
        for (const box of Object.values(BOXES))
            this.add_child(this[box]);
        Main.overview.connectObject(
            'showing', () => this.add_style_pseudo_class('overview'),
            'hiding', () => this.remove_style_pseudo_class('overview'), this);
    }

    vfunc_allocate(box) {
        this.view.allocate(box);
    }
});
// The same way in as GNOME's top bar has.
for (const name of ['addToStatusArea', '_addToPanelBox', '_onMenuSet']) {
    SidePanel.prototype[name] = function (...args) {
        return Main.panel.constructor.prototype[name].apply(this, args);
    };
}

export class BarPanel {
    /** screen: from screens.js. main: this bar is GNOME's own top bar. primary: the first bar. */
    constructor(bar, screen, {main, primary}) {
        this.bar = bar;
        this.options = bar.options;
        this.screen = screen;
        this.main = main;
        this.isPrimary = primary;
        this.scope = new Scope();
        this.monitor = Main.layoutManager.monitors[screen.index];
        this._taken = [];
    }

    /** Builds the bar. If this throws, destroy() still takes back whatever was there already. */
    open() {
        const {bar, main} = this;
        if (main) {
            this.panelBox = Main.layoutManager.panelBox;
            this.panel = Main.panel;
        } else {
            this.panelBox = new St.BoxLayout({name: 'panelBox', orientation: VERTICAL});
            this.panel = new SidePanel(this);
            this.panelBox.add_child(this.panel);
            // Placed before GNOME looks at it: a strip without a place would reserve the wrong edge.
            this._readPlace();
            this._place();
            Main.layoutManager.addChrome(this.panelBox, {affectsStruts: true, trackFullscreen: true});
            // Ctrl+Alt+Tab reaches this bar too.
            Main.ctrlAltTabManager.addGroup(this.panel, `${_('Top Bar')} ${this.screen.index + 1}`, 'shell-focus-top-bar-symbolic',
                {sortGroup: CtrlAltTab.SortGroup.TOP});
        }

        this.taskbar = new Taskbar(this);
        this.showApps = new ShowApps(this);
        this.desktopButton = new DesktopButton(this);
        for (const own of [this.taskbar, this.showApps, this.desktopButton])
            this.panel.add_child(own);
        this.mirrors = {};
        if (!main)
            this._mirror();
        this.style = new BarStyle(this);
        this.tray = new TrayStyle(this);
        this.hiding = new Hiding(this);

        this._fit = this.scope.beforeRedraw(() => this._place());
        this.scope.connect(this.panel, 'queue-relayout', () => {
            if (this.length === -1)
                this._fit();
        });
        this.scope.connect(this.panel, 'style-changed', () => this._setMargins());
        if (this._aboveBar)
            this.scope.connect(Main.layoutManager.panelBox, 'notify::height', this._fit);
        this._watchPointer();
        const {_delegate: before} = this.panel;
        this.panel._delegate = this.taskbar.emptyBar;
        this.scope.add(() => (this.panel._delegate = before));
        this.configure();
        this.options.watch(this.scope, LAYOUT_KEYS, this.scope.beforeRedraw(() => this.configure()));
    }

    get vertical() {
        return isVertical(this.edge);
    }

    get scale() {
        return St.ThemeContext.get_for_stage(global.stage).scale_factor;
    }

    /** The size of the bar in the settings' px: its icons are made for it. */
    get size() {
        return this._size;
    }

    /** How thick the bar is: at the side it makes room for the titles of windows. */
    get thickness() {
        const {options: o, _size: size} = this;
        const title = this.vertical ? o.titleWidth : 0;
        return title > 0 ? size + title + 8 : size;
    }

    // ---- place and size ---------------------------------------------------

    _readPlace() {
        const {options, screen} = this;
        const read = (key, fallback, valid) => Model.readScreen(options.get(key), screen, fallback, valid);
        this.edge = read('panel-positions', options.get('panel-position'), Model.isEdge);
        this._size = read('panel-sizes', options.get('panel-size'), Model.isSize);
        this.length = read('panel-lengths', 100, Model.isLength);
        this.anchor = read('panel-anchors', 'MIDDLE', Model.isAnchor);
        this.elements = Model.cleanElements(read('panel-element-positions', null, Model.isElements));
    }

    /** Reads where the bar goes and what is on it, and puts it there. */
    configure() {
        const before = this.edge;
        this._readPlace();
        for (const edge of Model.EDGES)
            this.panel.remove_style_class_name(`everbar-${edge.toLowerCase()}`);
        this.panel.add_style_class_name('everbar');
        this.panel.add_style_class_name(`everbar-${this.edge.toLowerCase()}`);
        const orientation = this.vertical ? VERTICAL : HORIZONTAL;
        for (const box of Object.values(BOXES)) {
            this.panel[box].orientation = orientation;
            this.panel[box][this.vertical ? 'add_style_class_name' : 'remove_style_class_name']('vertical');
        }
        this._setItems();
        this._setVerticalClock();
        this.taskbar.configure();
        this.showApps.configure();
        this.desktopButton.configure();
        this._place();
        this.style.update();
        this.tray.update();
        this.hiding.configure();
        this.panel.queue_relayout();
        if (before && before !== this.edge) {
            // An open menu would stay where the bar was.
            this.panel.menuManager.activeMenu?.close();
            this.bar.emitChanged();
        }
    }

    _place() {
        const monitor = Main.layoutManager.monitors[this.screen.index];
        if (!monitor)
            return;     // the screen is going away; the bars are built again in a moment
        this.monitor = monitor;
        const s = this.scale, {options} = this;
        this.geometry = placeBar(monitor, {
            edge: this.edge,
            size: this.thickness * s,
            length: this.length,
            content: this.length === -1 && this.taskbar ? this._contentLength() : undefined,
            anchor: this.anchor,
            along: options.get('panel-side-margins') * s,
            across: options.get('panel-top-bottom-margins') * s,
            above: this._aboveBar,
        });
        const {strip, bar} = this.geometry;
        const same = JSON.stringify(this.geometry);
        if (same === this._placed && this.panelBox.width === strip.width && this.panelBox.height === strip.height &&
            this.panelBox.x === strip.x && this.panelBox.y === strip.y)
            return;
        this._placed = same;
        this.panelBox.set_position(strip.x, strip.y);
        this.panelBox.set_size(strip.width, strip.height);
        this._setMargins();
        this.panel.set_size(bar.width, bar.height);
        this.style?.placed();
        this._clock?.update();
        this.hiding?.placed();
        this.bar.placed?.(this);
    }

    /** The height of GNOME's own bar, where it stays at the top of this screen. */
    get _aboveBar() {
        const keeps = this.options.get('stockgs-keep-top-panel') && this.screen.index === Main.layoutManager.primaryIndex;
        return keeps ? Main.layoutManager.panelBox.get_preferred_height(-1)[1] : 0;
    }

    // GNOME resets an actor's margins when its style changes (for the overview, say), so they are set again then.
    _setMargins() {
        if (!this.geometry)
            return;
        const {strip, bar} = this.geometry;
        this.panel.set({
            margin_left: bar.x,
            margin_top: bar.y,
            margin_right: Math.max(0, strip.width - bar.x - bar.width),
            margin_bottom: Math.max(0, strip.height - bar.y - bar.height),
        });
    }

    /** GNOME puts its panel box at the top; called right after, to put it back where it belongs. */
    replace() {
        this._placed = null;
        this._place();
    }

    // ---- what is on the bar -----------------------------------------------

    _actorOf(element) {
        if (element === 'showAppsButton')
            return this.showApps;
        if (element === 'taskbar')
            return this.taskbar;
        if (element === 'desktopButton')
            return this.desktopButton;
        if (element in BOXES)
            return this.panel[BOXES[element]];
        return this.main ? this._take(ROLES[element]) : this.mirrors[element]?.container;
    }

    _setItems() {
        this.items = [];
        for (const {element, visible, position} of this.elements) {
            const actor = this._actorOf(element);
            if (!actor)
                continue;
            const own = this._taken.find(t => t.container === actor);
            actor.visible = visible && (own ? own.visible : true);
            if (own)
                own.shown = actor.visible;
            this.items.push({id: element, actor, position, min: element === 'taskbar' ? 0 : -1});
        }
    }

    // GNOME's clock, system menu and Activities live inside its left, centre and right boxes. To put them
    // anywhere, the bar takes them out, and puts them back where they were in giveBack().
    _take(role) {
        const container = this.panel.statusArea[role]?.container;
        if (!container)
            return null;
        const parent = container.get_parent();
        const known = this._taken.find(t => t.container === container);
        if (parent === this.panel && known)
            return container;
        const place = {
            container, visible: container.visible,
            box: parent, index: parent ? parent.get_children().indexOf(container) : 0,
        };
        if (known)
            Object.assign(known, place);
        else
            this._taken.push(place);
        parent?.remove_child(container);
        this.panel.add_child(container);
        return container;
    }

    /** GNOME filled its boxes again (another session mode): take the things out again. */
    panelUpdated() {
        for (const t of this._taken) {
            if (t.container.get_parent() === this.panel)
                this._noticeVisible(t);
        }
        this._setItems();
        this.panel.queue_relayout();
    }

    // GNOME shows and hides its things too (the lock screen has no clock on the bar): its word counts.
    _noticeVisible(t) {
        if (t.container.visible !== t.shown)
            t.visible = t.container.visible;
    }

    _giveBack() {
        for (const t of this._taken.reverse()) {
            const {container, box, index} = t;
            if (container.get_parent() !== this.panel)
                continue;       // GNOME has it already
            this._noticeVisible(t);
            this.panel.remove_child(container);
            container.visible = t.visible;
            box?.insert_child_at_index(container, Math.min(index, box.get_n_children()));
        }
        this._taken = [];
    }

    // The other screens show GNOME's clock and system menu too; a click opens the one real menu there.
    _mirror() {
        for (const element of ['activitiesButton', 'dateMenu', 'systemMenu']) {
            const source = Main.panel.statusArea[ROLES[element]];
            if (!source)
                continue;
            const mirror = new MirrorButton(this, source, element);
            this.mirrors[element] = mirror;
            this.panel.add_child(mirror.container);
            // Under GNOME's own names, so whoever looks a clock up on this bar finds one.
            this.panel.statusArea[ROLES[element]] = mirror;
        }
    }

    _setVerticalClock() {
        const want = this.main && this.vertical;
        if (want && !this._clock)
            this._clock = new VerticalClock(Main.panel.statusArea, this);
        else if (!want && this._clock)
            this._clock = this._clock.destroy();
    }

    // ---- layout -----------------------------------------------------------

    /** How wide the text of a clock can be on a bar at the side. */
    get clockRoom() {
        return this.thickness * this.scale - 2 * this._padding.across - 2 * this.scale;
    }

    get _padding() {
        const s = this.scale;
        return {
            along: this.options.get('panel-side-padding') * s,
            across: this.options.get('panel-top-bottom-padding') * s,
        };
    }

    _natural(actor, across) {
        if (!actor.visible)
            return 0;
        return Math.ceil(this.vertical ? actor.get_preferred_height(across)[1] : actor.get_preferred_width(across)[1]);
    }

    _contentLength() {
        const across = Math.max(1, this.thickness * this.scale - 2 * this._padding.across);
        return this.items.reduce((sum, i) => sum + this._natural(i.actor, across), 2 * this._padding.along);
    }

    /** The panel's allocation, for GNOME's panel and ours. */
    allocate(box) {
        const {panel, vertical} = this;
        panel.set_allocation(box);
        const width = box.x2 - box.x1, height = box.y2 - box.y1;
        const pad = this._padding;
        const [full, thick] = vertical ? [height, width] : [width, height];
        const length = Math.max(0, full - 2 * pad.along);
        const across = Math.max(1, thick - 2 * pad.across);

        const items = this.items.filter(i => i.actor.get_parent() === panel).map(i => {
            const natural = this._natural(i.actor, across);
            return {id: i.id, position: i.position, natural, min: i.min === -1 ? natural : i.min};
        });
        const {strip, bar} = this.geometry;
        const center = vertical
            ? strip.height / 2 - bar.y - pad.along
            : strip.width / 2 - bar.x - pad.along;
        const places = arrange(items, length, center);
        const mirrored = !vertical && panel.get_text_direction() === Clutter.TextDirection.RTL;

        const child = new Clutter.ActorBox();
        for (const {id, actor} of this.items) {
            const place = places.get(id);
            if (!place)
                continue;
            const start = pad.along + (mirrored ? length - place.start - place.size : place.start);
            if (vertical) {
                child.set_origin(pad.across, start);
                child.set_size(across, place.size);
            } else {
                child.set_origin(start, pad.across);
                child.set_size(place.size, across);
            }
            actor.allocate(child);
        }
        this.style.allocate(width, height);
    }

    // ---- pointer ----------------------------------------------------------

    _watchPointer() {
        const {panel, scope} = this;
        const click = new Clutter.ClickGesture({required_button: Clutter.BUTTON_SECONDARY, recognize_on_press: true});
        click.connect('recognize', () => {
            const {x, y} = click.get_coords_abs();
            if (this.isEmptyAt(x, y))
                barMenu(this).openAt(x, y);
        });
        panel.add_action(click);
        scope.add(() => panel.remove_action(click));
        scope.connect(panel, 'scroll-event', (_a, event) => scrollBar(this, event));

        // Pulling at the empty bar takes the maximised window beside it along, on every edge and every screen.
        // GNOME's own way of doing that only knows a bar at the top, and does it with any button.
        const drag = new Clutter.ClickGesture({required_button: Clutter.BUTTON_PRIMARY, recognize_on_press: true});
        drag.connect('recognize', () => this._dragWindow(drag));
        panel.add_action_full('everbar-window-drag', Clutter.EventPhase.TARGET, drag);
        scope.add(() => panel.remove_action(drag));
        const gnomes = this.main ? panel._clickGesture : null;
        gnomes?.set_enabled(false);
        scope.add(() => gnomes?.set_enabled(true));
    }

    _dragWindow(gesture) {
        const {vertical} = this;
        const at = gesture.get_coords_abs();
        const beside = ({x, y, width, height}) => (vertical ? at.y > y && at.y < y + height : at.x > x && at.x < x + width);
        const windows = global.display.sort_windows_by_stacking(
            global.workspace_manager.get_active_workspace().list_windows()).reverse();
        const window = windows.find(w => w.get_monitor() === this.screen.index && w.showing_on_its_workspace() &&
            w.get_window_type() !== Meta.WindowType.DESKTOP &&
            (vertical ? w.maximized_horizontally : w.maximized_vertically) && beside(w.get_frame_rect()));
        if (!window || Main.overview.visible)
            return;
        const event = gesture.get_point_event(0);
        const sprite = global.stage.get_context().get_backend().get_sprite(global.stage, event);
        window.begin_grab_op(Meta.GrabOp.MOVING, sprite, event.get_time(), at);
    }

    /** Nothing that takes clicks itself is under this point of the bar. */
    isEmptyAt(x, y) {
        const actor = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
        return actor === this.panel || actor === this.taskbar || Object.values(BOXES).some(b => this.panel[b] === actor);
    }

    /** The bar on the screen, in stage pixels (where it is when it isn't hidden). */
    get rect() {
        const {strip, bar} = this.geometry;
        return {x: strip.x + bar.x, y: strip.y + bar.y, width: bar.width, height: bar.height};
    }

    destroy() {
        this.scope.dispose();
        for (const part of ['hiding', 'tray', 'style', '_clock', 'taskbar', 'showApps', 'desktopButton'])
            this[part]?.destroy();
        this._clock = null;
        if (!this.panelBox)
            return;
        if (!this.main) {
            for (const mirror of Object.values(this.panel?.statusArea ?? {}))
                mirror.destroy();
            Main.layoutManager.removeChrome(this.panelBox);
            this.panelBox.destroy();
            return;
        }
        this._giveBack();
        const {panel} = this;
        for (const box of Object.values(BOXES)) {
            panel[box].orientation = HORIZONTAL;
            panel[box].visible = true;
            panel[box].remove_style_class_name('vertical');
        }
        for (const name of ['everbar', ...Model.EDGES.map(e => `everbar-${e.toLowerCase()}`)])
            panel.remove_style_class_name(name);
        panel.set({margin_left: 0, margin_top: 0, margin_right: 0, margin_bottom: 0});
        panel.set_size(-1, -1);
        panel.queue_relayout();
    }
}
