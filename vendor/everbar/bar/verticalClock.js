// SPDX-License-Identifier: GPL-2.0-or-later
// On a bar at the side of the screen, "Fri 25 Dec 14:05" doesn't fit next to itself: one part per line.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {clockLayouts} from './clockText.js';

const SMALL = 85;

/** Writes `text` on `label` in as few lines as fit on a bar `room` stage pixels wide. */
export function writeClock(label, text, room) {
    const key = `${text}/${room}`;
    if (label._written === key || !label.get_stage())
        return;
    label._written = key;
    const layouts = clockLayouts(text).map(lines => lines.join('\n'));
    const last = layouts.pop();
    // Rather a little smaller than a time without its colon.
    for (const [lines, small] of [...layouts.map(l => [l, false]), [layouts.at(-1), true], [last, false]]) {
        label.text = lines;
        // Not a style class: a new style would ask for the clock to be written again.
        if (small)
            label.clutter_text.set_markup(`<span size="${SMALL}%">${GLib.markup_escape_text(lines, -1)}</span>`);
        if (label.get_preferred_width(-1)[1] <= room)
            return;
    }
}

/** Whether GNOME's icons fit beside each other in `room` stage pixels, however they stand now. */
export function rowFits(icons, room) {
    const width = actor => {
        if (!actor.visible)
            return 0;
        if (!(actor instanceof St.BoxLayout))
            return actor.get_preferred_width(-1)[1];
        const parts = actor.get_children().map(width).filter(Boolean);
        return parts.reduce((sum, w) => sum + w, 0) + Math.max(0, parts.length - 1) * actor.get_theme_node().get_length('spacing');
    };
    return Boolean(icons.get_stage()) && width(icons) <= room;
}

export class VerticalClock {
    constructor(statusArea, view) {
        this._view = view;
        const menu = statusArea.dateMenu;
        this._label = menu?._clockDisplay;
        this._boxes = [];
        this._icons = statusArea.quickSettings?._indicators;
        if (this._icons) {
            this._iconsAlign = this._icons.x_align;
            this._icons.add_style_class_name('everbar-side-icons');
            const look = view.scope.beforeRedraw(() => this._icons && this._turnIcons());
            this._iconsId = this._icons.connect('queue-relayout', look);
            this._iconsGone = this._icons.connect('destroy', () => (this._icons = null));
            this._turnIcons();
        }
        const box = this._label?.get_parent();
        if (!box)
            return;
        this._stand(box);
        this._own = new St.Label({style_class: 'clock everbar-vertical-clock', x_align: Clutter.ActorAlign.CENTER});
        this._own.clutter_text.set({
            line_alignment: Pango.Alignment.CENTER, ellipsize: Pango.EllipsizeMode.NONE,
        });
        box.insert_child_above(this._own, this._label);
        this._label.hide();
        this._id = this._label.connect('notify::text', () => this.update());
        this._own.connect('style-changed', () => {
            this._own._written = null;
            this.update();
        });
        this._gone = this._label.connect('destroy', () => {
            this._label = null;
            this._own = null;
        });
        this.update();
    }

    // Below each other, or beside each other where the bar is wide enough.
    _turnIcons() {
        const stand = !rowFits(this._icons, this._view.clockRoom);
        if (stand === this._iconsStand)
            return;
        this._iconsStand = stand;
        if (stand)
            this._stand(this._icons);
        else
            this._lie(this._icons);
        this._icons.x_align = stand ? this._iconsAlign : Clutter.ActorAlign.CENTER;
    }

    _stand(box) {
        box.orientation = Clutter.Orientation.VERTICAL;
        box.add_style_class_name('everbar-vertical');
        this._boxes.push(box);
        for (const child of box.get_children()) {
            if (child instanceof St.BoxLayout)
                this._stand(child);
        }
    }

    _lie(top = null) {
        for (const box of this._boxes.filter(b => !top || top.contains(b))) {
            box.orientation = Clutter.Orientation.HORIZONTAL;
            box.remove_style_class_name('everbar-vertical');
        }
        this._boxes = this._boxes.filter(b => top && !top.contains(b));
    }

    update() {
        if (this._icons)
            this._turnIcons();
        if (this._own)
            writeClock(this._own, this._label.text, this._view.clockRoom);
    }

    destroy() {
        if (this._icons) {
            this._icons.disconnect(this._iconsId);
            this._icons.disconnect(this._iconsGone);
            this._icons.x_align = this._iconsAlign;
            this._icons.remove_style_class_name('everbar-side-icons');
            this._icons = null;
        }
        this._lie();
        if (this._own) {
            this._label.disconnect(this._id);
            this._label.disconnect(this._gone);
            this._own.destroy();
            this._label.show();
        }
        return null;
    }
}
