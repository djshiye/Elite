// SPDX-License-Identifier: GPL-2.0-or-later
// "What's on the bar": the things on it, their order, where they sit and whether they show.
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk';

import {readValue, resetValue, shownScreen, valueChanged, writeValue} from './barValues.js';
import {moved, primaryScreen} from '../shared/model.js';
import {actionRow, iconButton, label, resetButton, switchRow} from './rows.js';

const NAMES = {
    showAppsButton: ['Show apps button', 'Opens the grid of all your apps'],
    activitiesButton: ['Activities button', 'Opens the overview'],
    leftBox: ['Left-side menus', 'Items other extensions put on the left'],
    taskbar: ['Your apps', 'Pinned and running apps'],
    centerBox: ['Middle items', 'Items other extensions put in the middle'],
    rightBox: ['Status icons', 'Items on the right, such as tray icons'],
    dateMenu: ['Clock and calendar', 'The time, the date and your notifications'],
    systemMenu: ['Quick settings', 'Network, sound, power and more'],
    desktopButton: ['Show desktop button', 'A thin strip that hides all windows'],
};

const PLACES = [
    ['stackedTL', 'At the start'],
    ['stackedBR', 'At the end'],
    ['centerMonitor', 'In the middle'],
    ['centered', 'In the free space'],
];

export function elementsGroups(ctx, page) {
    const {settings} = ctx;
    const group = new Adw.PreferencesGroup({
        title: 'What’s on the bar',
        description: 'Drag or use the arrows to change the order. “Start” is the left end, or the top.',
    });
    const reset = resetButton('What’s on the bar', () => resetValue(ctx, 'elements', target()));
    group.set_header_suffix(reset);
    page.add(group);

    // With the same layout everywhere, the main screen's list is the one in use.
    const synced = () => settings.get_boolean('panel-element-positions-monitors-sync');
    const target = () => synced() ? null : ctx.scope;
    const current = () => readValue(ctx, 'elements',
        synced() ? primaryScreen(ctx.screens, settings.get_string('primary-monitor')) : shownScreen(ctx));
    const save = list => writeValue(ctx, 'elements', list, target());

    const move = (element, to) => {
        const list = current();
        save(moved(list, list.findIndex(e => e.element === element), to));
    };
    const change = (element, patch) => save(current().map(e => e.element === element ? {...e, ...patch} : e));

    const rows = new Map();
    let showing = false;
    for (const [element, [title, subtitle]] of Object.entries(NAMES)) {
        const row = actionRow(title, subtitle);
        const handle = new Gtk.Image({icon_name: 'list-drag-handle-symbolic', tooltip_text: 'Drag to move'});
        handle.cursor = Gdk.Cursor.new_from_name('grab', null);
        row.add_prefix(handle);

        const places = new Gtk.DropDown({
            model: Gtk.StringList.new(PLACES.map(p => p[1])), valign: Gtk.Align.CENTER,
        });
        label(places, `Where ${title} sits`);
        const up = iconButton('go-up-symbolic', `Move ${title} up`);
        const down = iconButton('go-down-symbolic', `Move ${title} down`);
        const toggle = new Gtk.Switch({valign: Gtk.Align.CENTER});
        label(toggle, `Show ${title}`);
        const arrows = new Gtk.Box();
        arrows.append(up);
        arrows.append(down);
        row.add_suffix(places);
        row.add_suffix(arrows);
        row.add_suffix(toggle);
        row.activatable_widget = toggle;

        places.connect('notify::selected', () => {
            if (!showing)
                change(element, {position: PLACES[places.selected][0]});
        });
        toggle.connect('notify::active', () => {
            if (!showing)
                change(element, {visible: toggle.active});
        });
        const step = (button, by) => button.connect('clicked', () => {
            move(element, current().findIndex(e => e.element === element) + by);
            // Keep the keyboard on the row that moved.
            const other = by < 0 ? down : up;
            (button.sensitive ? button : other).grab_focus();
        });
        step(up, -1);
        step(down, 1);

        const drag = new Gtk.DragSource({actions: Gdk.DragAction.MOVE});
        drag.connect('prepare', () => {
            const value = new GObject.Value();
            value.init(GObject.TYPE_STRING);
            value.set_string(element);
            return Gdk.ContentProvider.new_for_value(value);
        });
        drag.connect('drag-begin', () => drag.set_icon(new Gtk.WidgetPaintable({widget: row}), 0, 0));
        handle.add_controller(drag);
        const drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE);
        drop.connect('drop', (_t, dragged) => {
            if (!rows.has(dragged) || dragged === element)
                return false;
            move(dragged, current().findIndex(e => e.element === element));
            return true;
        });
        row.add_controller(drop);
        rows.set(element, {row, places, up, down, toggle});
    }

    let order = [];
    const refresh = () => {
        const list = current();
        showing = true;
        const next = list.map(e => e.element);
        if (next.join() !== order.join()) {
            for (const element of order)
                group.remove(rows.get(element).row);
            for (const element of next)
                group.add(rows.get(element).row);
            order = next;
        }
        list.forEach((e, i) => {
            const r = rows.get(e.element);
            r.places.selected = PLACES.findIndex(p => p[0] === e.position);
            r.places.sensitive = e.visible;
            r.toggle.active = e.visible;
            r.up.sensitive = i > 0;
            r.down.sensitive = i < list.length - 1;
        });
        showing = false;
        reset.visible = valueChanged(ctx, 'elements', target());
    };
    ctx.watchScreens(['panel-element-positions', 'panel-element-positions-monitors-sync', 'primary-monitor'], refresh);

    const everywhere = new Adw.PreferencesGroup();
    everywhere.add(switchRow(ctx, 'panel-element-positions-monitors-sync', 'Same layout on every screen',
        'Turn off to arrange each screen’s bar on its own, using “Screen” at the top'));
    page.add(everywhere);
    ctx.onScreens(() => {
        everywhere.visible = ctx.screens.length !== 1;
    });
}
