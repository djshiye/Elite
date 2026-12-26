// SPDX-License-Identifier: GPL-2.0-or-later
// The icons on their grid, and which of them are selected. It knows where everything is; what a person does with it
// is in input.js.
import Gdk from 'gi://Gdk?version=4.0';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk?version=4.0';
import Pango from 'gi://Pango';

import {cellAt, gridSize, inOrder, layout, metrics, origin} from './grid.js';
import {sortItems} from './sort.js';

const Icon = GObject.registerClass(class DesktopIcon extends Gtk.Box {
    _init(item, iconSize, cell) {
        super._init({
            orientation: Gtk.Orientation.VERTICAL, spacing: 4, css_classes: ['icon'],
            width_request: cell.width - 8, can_focus: false,
        });
        this.image = new Gtk.Image({pixel_size: iconSize, halign: Gtk.Align.CENTER, css_classes: ['picture']});
        this.label = new Gtk.Label({
            justify: Gtk.Justification.CENTER, wrap: true, wrap_mode: Pango.WrapMode.WORD_CHAR, lines: 2,
            ellipsize: Pango.EllipsizeMode.END, max_width_chars: 1, halign: Gtk.Align.FILL, xalign: 0.5,
        });
        this.append(this.image);
        this.append(this.label);
        this.update(item);
    }

    update(item) {
        this.label.label = item.label.replace(/\s+/g, ' ');
        this.update_property([Gtk.AccessibleProperty.LABEL], [item.label]);
        let texture = null;
        if (item.thumbnail) {
            try {
                texture = Gdk.Texture.new_from_filename(item.thumbnail);
            } catch {
                // a broken thumbnail: the file type's icon
            }
        }
        if (texture)
            this.image.set_from_paintable(texture);
        else
            this.image.set_from_gicon(item.icon);
        if (texture)
            this.image.add_css_class('thumbnail');
        else
            this.image.remove_css_class('thumbnail');
    }
});

export class Canvas {
    constructor(settings, model) {
        this._settings = settings;
        this._model = model;
        this._icons = new Map();
        this.cells = new Map();
        this.selection = new Set();
        this.anchor = null;
        this.cursor = null;
        /** The screen's work area, as the shell says it. Nothing is placed before that is known. */
        this.area = null;
        this.wanted = new Map();        // id → cell for files that are on their way here
        this.cell = metrics(settings.get_int('icon-size'));
        this.size = {cols: 1, rows: 1};

        this.widget = new Gtk.Fixed({css_classes: ['canvas'], focusable: true, hexpand: true, vexpand: true});
        this.scroller = new Gtk.ScrolledWindow({
            child: this.widget, hscrollbar_policy: Gtk.PolicyType.AUTOMATIC, vscrollbar_policy: Gtk.PolicyType.EXTERNAL,
        });
        // The columns go from left to right in every language, so that is where it starts too.
        for (const part of [this.scroller, this.scroller.child])
            part.set_direction(Gtk.TextDirection.LTR);
        this.band = new Gtk.Box({css_classes: ['rubberband'], visible: false, can_target: false});
        this.widget.put(this.band, 0, 0);
    }

    get items() {
        return this._model.items;
    }

    /** For another icon size or font: every icon is made again. */
    reset() {
        for (const icon of this._icons.values())
            this.widget.remove(icon);
        this._icons.clear();
        const text = this.widget.create_pango_layout('Ag');
        this.cell = metrics(this._settings.get_int('icon-size'), text.get_pixel_size()[1]);
        this.update();
    }

    sorted(ids = [...this.items.keys()]) {
        return sortItems(ids.map(id => this.items.get(id)), this._settings.get_string('sort-by'),
            this._settings.get_boolean('folders-first')).map(item => item.id);
    }

    /** Brings the screen up to date with the model. */
    update() {
        if (!this.area)
            return;
        const {items} = this;
        for (const [id, icon] of this._icons) {
            if (!items.has(id)) {
                this.widget.remove(icon);
                this._icons.delete(id);
                this.selection.delete(id);
            }
        }
        for (const [id, item] of items) {
            const icon = this._icons.get(id);
            if (icon) {
                icon.update(item);
            } else {
                const made = new Icon(item, this._settings.get_int('icon-size'), this.cell);
                if (this.selection.has(id))
                    made.add_css_class('selected');
                this.widget.put(made, 0, 0);
                this._icons.set(id, made);
                this.band.insert_after(this.widget, made);
            }
        }
        this.size = gridSize(this.area, this.cell, items.size);
        this._place();
    }

    _place() {
        const ids = this.sorted();
        if (this._settings.get_boolean('keep-arranged')) {
            this.cells = inOrder(ids, this.size);
        } else {
            const saved = new Map(this._model.positions);
            for (const [id, cell] of this.wanted) {
                if (this.items.has(id)) {
                    saved.set(id, cell);
                    this._model.setPosition(id, cell);
                    this.wanted.delete(id);
                }
            }
            const {cells, fresh} = layout(ids, saved, this.size);
            this.cells = cells;
            for (const id of fresh)
                this._model.setPosition(id, cells.get(id));
        }
        for (const [id, cell] of this.cells) {
            const {x, y} = origin(cell, this.cell);
            this.widget.move(this._icons.get(id), x + 4, y);
        }
    }

    /** Sorts everything once, and remembers that. */
    arrange() {
        const cells = inOrder(this.sorted(), this.size);
        for (const [id, cell] of cells)
            this._model.setPosition(id, cell);
        this._place();
    }

    cellAt(x, y) {
        return cellAt(x, y, this.cell, this.size);
    }

    /** {x, y, width, height} of what is drawn for an icon. */
    rectOf(id) {
        const icon = this._icons.get(id);
        const [ok, bounds] = icon.compute_bounds(this.widget);
        return ok ? {x: bounds.get_x(), y: bounds.get_y(), width: bounds.get_width(), height: bounds.get_height()}
            : {x: 0, y: 0, width: 0, height: 0};
    }

    rects() {
        return new Map([...this._icons.keys()].map(id => [id, this.rectOf(id)]));
    }

    idAt(x, y) {
        for (const id of this._icons.keys()) {
            const r = this.rectOf(id);
            if (x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height)
                return id;
        }
        return null;
    }

    /** Scrolls until an icon is wholly in view, when there are more columns than fit. */
    reveal(id) {
        const cell = this.cells.get(id);
        if (!cell)
            return;
        const {x} = origin(cell, this.cell);
        this.scroller.hadjustment.clamp_page(x - origin({col: 0, row: 0}, this.cell).x, x + this.cell.width);
    }

    iconOf(id) {
        return this._icons.get(id) ?? null;
    }

    select(ids) {
        this.selection = new Set(ids);
        for (const [id, icon] of this._icons) {
            if (this.selection.has(id))
                icon.add_css_class('selected');
            else
                icon.remove_css_class('selected');
        }
    }

    selected() {
        return [...this.selection].map(id => this.items.get(id)).filter(item => item);
    }

    mark(id, className) {
        for (const [other, icon] of this._icons) {
            if (other === id)
                icon.add_css_class(className);
            else
                icon.remove_css_class(className);
        }
    }

    showBand(rect) {
        this.band.visible = !!rect;
        if (!rect)
            return;
        this.band.set_size_request(Math.round(rect.width), Math.round(rect.height));
        this.widget.move(this.band, rect.x, rect.y);
    }
}
