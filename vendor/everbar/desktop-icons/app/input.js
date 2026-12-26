// SPDX-License-Identifier: GPL-2.0-or-later
// What a person does with pointer and keyboard: selecting, opening, dragging and dropping.
import Gdk from 'gi://Gdk?version=4.0';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk?version=4.0';

import {isSameDrive} from './files.js';
import {moveCells, neighbour} from './grid.js';
import {band, bandSelection, range} from './select.js';

const {CONTROL_MASK: CTRL, SHIFT_MASK: SHIFT} = Gdk.ModifierType;
const ARROWS = {[Gdk.KEY_Left]: 'left', [Gdk.KEY_Right]: 'right', [Gdk.KEY_Up]: 'up', [Gdk.KEY_Down]: 'down'};
const BOTH = Gdk.DragAction.COPY | Gdk.DragAction.MOVE;

export function connectInput(canvas, actions, settings, model, window) {
    connectPointer(canvas, actions, settings);
    connectDrag(canvas, actions, settings, model);
    connectKeys(canvas, actions, window);
}

function connectPointer(canvas, actions, settings) {
    const {widget} = canvas;
    let openOnRelease = null, narrowOnRelease = null, menuOnRelease = null;

    const menuAt = (id, x, y) => {
        if (!id)
            canvas.select([]);
        else if (!canvas.selection.has(id))
            canvas.select([id]);
        canvas.cursor = canvas.anchor = id;
        actions.menu(id, x, y);
    };

    const click = new Gtk.GestureClick({button: 0});
    click.connect('pressed', (_g, presses, x, y) => {
        widget.grab_focus();
        openOnRelease = narrowOnRelease = menuOnRelease = null;
        const button = click.get_current_button();
        const state = click.get_current_event_state();
        const id = canvas.idAt(x, y);
        if (button === Gdk.BUTTON_SECONDARY) {
            menuAt(id, x, y);
            return;
        }
        if (button !== Gdk.BUTTON_PRIMARY)
            return;
        if (!id) {
            if (!(state & (CTRL | SHIFT)))
                canvas.select([]);
            return;
        }
        canvas.cursor = id;
        if (state & CTRL) {
            const next = new Set(canvas.selection);
            if (!next.delete(id))
                next.add(id);
            canvas.select(next);
            canvas.anchor = id;
        } else if (state & SHIFT) {
            canvas.select(range(canvas.cells, canvas.anchor, id));
        } else {
            canvas.anchor = id;
            // Pressing one of several selected ones may be the start of dragging them all.
            if (!canvas.selection.has(id))
                canvas.select([id]);
            else
                narrowOnRelease = id;
            if (settings.get_boolean('single-click'))
                openOnRelease = id;
            else if (presses === 2)
                actions.open([id]);
        }
    });
    click.connect('released', (_g, _n, x, y) => {
        if (menuOnRelease)
            menuAt(menuOnRelease, x, y);
        else if (narrowOnRelease)
            canvas.select([narrowOnRelease]);
        if (openOnRelease && canvas.idAt(x, y) === openOnRelease)
            actions.open([openOnRelease]);
        openOnRelease = narrowOnRelease = menuOnRelease = null;
    });
    widget.add_controller(click);

    // A finger held down opens the menu. On an icon that waits until it is lifted, as it may go on to drag the icon.
    const press = new Gtk.GestureLongPress({touch_only: true});
    press.connect('pressed', (_g, x, y) => {
        const id = canvas.idAt(x, y);
        openOnRelease = narrowOnRelease = null;
        menuOnRelease = id;
        if (!id) {
            press.set_state(Gtk.EventSequenceState.CLAIMED);
            menuAt(null, x, y);
        }
    });
    widget.add_controller(press);

    // The rubber band, from a press on empty space.
    const rubber = new Gtk.GestureDrag();
    let start = null, before = null, mode = '';
    rubber.connect('drag-begin', (_g, x, y) => {
        start = canvas.idAt(x, y) ? null : [x, y];
        if (!start) {
            rubber.set_state(Gtk.EventSequenceState.DENIED);
            return;
        }
        const state = rubber.get_current_event_state();
        mode = state & CTRL ? 'toggle' : state & SHIFT ? 'add' : '';
        before = new Set(canvas.selection);
    });
    rubber.connect('drag-update', (_g, dx, dy) => {
        if (!start)
            return;
        const area = band(...start, start[0] + dx, start[1] + dy);
        canvas.showBand(area);
        canvas.select(bandSelection(canvas.rects(), area, before, mode));
    });
    const end = () => canvas.showBand(null);
    rubber.connect('drag-end', end);
    rubber.connect('cancel', end);
    widget.add_controller(rubber);

    const motion = new Gtk.EventControllerMotion();
    motion.connect('motion', (_c, x, y) => canvas.mark(canvas.idAt(x, y), 'hover'));
    motion.connect('leave', () => canvas.mark(null, 'hover'));
    widget.add_controller(motion);

    // The wheel moves along the columns when there are more than fit.
    const wheel = new Gtk.EventControllerScroll({flags: Gtk.EventControllerScrollFlags.VERTICAL});
    wheel.connect('scroll', (_c, _dx, dy) => {
        canvas.scroller.hadjustment.value += dy * canvas.cell.width;
        return true;
    });
    widget.add_controller(wheel);
}

function connectDrag(canvas, actions, settings, model) {
    const {widget} = canvas;
    let dragged = null;             // {ids, anchor} while our own icons are on the way

    const source = new Gtk.DragSource({actions: BOTH});
    source.connect('prepare', (_s, x, y) => {
        const id = canvas.idAt(x, y);
        if (!id)
            return null;
        if (!canvas.selection.has(id))
            canvas.select([id]);
        dragged = {ids: [...canvas.selection], anchor: id};
        // Home and Trash move about on the desktop, but no other app gets hold of them.
        const files = canvas.selected().filter(item => !item.special).map(item => item.file);
        const icon = canvas.iconOf(id);
        const rect = canvas.rectOf(id);
        source.set_icon(Gtk.WidgetPaintable.new(icon).get_current_image(), x - rect.x, y - rect.y);
        // There is no empty list of files: an empty text stands for them.
        return Gdk.ContentProvider.new_for_value(files.length ? Gdk.FileList.new_from_array(files) : '');
    });
    const finished = () => {
        dragged = null;
        model.queue();
    };
    source.connect('drag-end', finished);
    source.connect('drag-cancel', () => {
        finished();
        return false;
    });
    widget.add_controller(source);

    const target = new Gtk.DropTarget({actions: BOTH});
    target.set_gtypes([Gdk.FileList.$gtype, GObject.TYPE_STRING]);
    // Text is only for Home and Trash on their way. From elsewhere, files are all that is taken.
    target.connect('accept', (_t, drop) => drop.get_drag() !== null ||
        drop.get_formats().union_deserialize_gtypes().contain_gtype(Gdk.FileList.$gtype));
    const folderAt = (x, y) => {
        const id = canvas.idAt(x, y);
        const item = id && canvas.items.get(id);
        return item?.isFolder && !dragged?.ids.includes(id) ? item : null;
    };
    const hover = (_t, x, y) => {
        canvas.mark(folderAt(x, y)?.id ?? null, 'drop');
        const offered = target.get_current_drop()?.get_actions() ?? BOTH;
        return offered & Gdk.DragAction.MOVE ? Gdk.DragAction.MOVE : Gdk.DragAction.COPY;
    };
    target.connect('enter', hover);
    target.connect('motion', hover);
    target.connect('leave', () => canvas.mark(null, 'drop'));
    target.connect('drop', (_t, value, x, y) => {
        const drop = target.get_current_drop();
        const own = drop.get_drag() ? dragged : null;
        const folder = folderAt(x, y);
        const cell = canvas.cellAt(x, y);
        canvas.mark(null, 'drop');
        const wantsMove = drop.get_actions() === Gdk.DragAction.MOVE;
        const files = own ? own.ids.map(id => canvas.items.get(id)).filter(i => i && !i.special).map(i => i.file)
            : value.get_files();
        if (own && !files.length) {
            place(own, cell);
        } else if (folder?.special === 'trash') {
            actions.trashFiles(files);
        } else if (folder) {
            intoFolder(files, folder.file, wantsMove);
        } else if (own) {
            place(own, cell);
        } else {
            onto(files, cell, wantsMove);
        }
        return true;
    });
    widget.add_controller(target);

    // Across drives a plain drag copies, as in Files.
    async function intoFolder(files, folder, wantsMove) {
        const isMove = wantsMove && files.length > 0 && await isSameDrive(files[0], folder);
        actions.transfer(files, folder, isMove);
    }

    function place(own, cell) {
        if (settings.get_boolean('keep-arranged') || !canvas.cells.has(own.anchor))
            return;
        const ids = own.ids.filter(id => canvas.cells.has(id));
        for (const [id, to] of moveCells(canvas.cells, ids, canvas.cells.get(own.anchor), cell, canvas.size))
            model.setPosition(id, to);
        canvas.update();
    }

    async function onto(files, cell, wantsMove) {
        if (!model.folder)
            return;
        // What is here already only moves to another place.
        const here = files.filter(f => f.get_parent()?.equal(model.folder));
        if (here.length === files.length) {
            const id = files[0]?.get_basename();
            if (canvas.cells.has(id))
                place({ids: files.map(f => f.get_basename()), anchor: id}, cell);
            return;
        }
        const isMove = wantsMove && await isSameDrive(files[0], model.folder);
        actions.transfer(files, model.folder, isMove, cell);
    }
}

function connectKeys(canvas, actions, window) {
    const keys = new Gtk.EventControllerKey();
    keys.connect('key-pressed', (_c, key, _code, state) => {
        const ctrl = !!(state & CTRL), shift = !!(state & SHIFT);
        const letter = String.fromCodePoint(Gdk.keyval_to_unicode(Gdk.keyval_to_lower(key)) || 0);
        if (ARROWS[key]) {
            const from = canvas.cells.has(canvas.cursor) ? canvas.cursor : null;
            const to = from ? neighbour(canvas.cells, from, ARROWS[key]) : canvas.sorted()[0];
            if (to) {
                canvas.cursor = to;
                if (!shift)
                    canvas.anchor = to;
                canvas.select(shift ? range(canvas.cells, canvas.anchor, to) : [to]);
                canvas.reveal(to);
            }
        } else if (ctrl && shift && letter === 'n') {
            actions.newFolder();
        } else if (ctrl && letter === 'a') {
            canvas.select(canvas.cells.keys());
        } else if (ctrl && letter === 'c') {
            actions.copy(false);
        } else if (ctrl && letter === 'x') {
            actions.copy(true);
        } else if (ctrl && letter === 'v') {
            actions.paste();
        } else if (key === Gdk.KEY_Return || key === Gdk.KEY_KP_Enter) {
            actions.open([...canvas.selection]);
        } else if (key === Gdk.KEY_F2) {
            actions.rename();
        } else if (key === Gdk.KEY_Delete || key === Gdk.KEY_KP_Delete) {
            actions.trash();
        } else if (key === Gdk.KEY_Escape) {
            canvas.select([]);
        } else if (key === Gdk.KEY_Menu || (shift && key === Gdk.KEY_F10)) {
            const id = canvas.selection.has(canvas.cursor) ? canvas.cursor : [...canvas.selection][0] ?? null;
            canvas.reveal(id);
            const rect = id ? canvas.rectOf(id) : {x: canvas.scroller.hadjustment.value + 40, y: 40, width: 0, height: 0};
            actions.menu(id, rect.x + rect.width / 2, rect.y + rect.height / 2);
        } else {
            return false;
        }
        return true;
    });
    canvas.widget.add_controller(keys);
    window.set_focus(canvas.widget);
}
