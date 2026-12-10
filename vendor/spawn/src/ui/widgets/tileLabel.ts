// TileLabel: the name under a tile's icon (pinned tiles, All apps tiles, folder tiles).
//
// With `multi-lined-labels` the label always takes exactly two lines of height, so the tiles of a row
// stay the same height and a long name wraps once before its ellipsis. Clutter.Text measures a wrapped
// AND ellipsized text as one line, so a fixed em height (which depends on the font and the scale) cannot
// be right everywhere; TwoLineLabel doubles the measured line height instead. Lines break between words while every
// word fits the width, so a short name is never chopped into pieces ("Bottl-es"). Pango does not ellipsize a word that
// is wider than a wrapped line (it would draw over the next tile), so when a word does not fit TwoLineLabel lets that
// label break inside words too (still two lines, then "…"), and never inserts a made-up hyphen.
//
// Public API:
//   makeTileLabel(text, multiLine): St.Label   a TwoLineLabel when multiLine, else a plain one-line St.Label
//   styleTileLabel(label, multiLine)           ellipsis, and the wrapping setup when multiLine

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

class TwoLineLabel extends St.Label {
    static {
        GObject.registerClass(this);
    }

    private _wrapIdle = 0;
    private _wrapKey = '';

    constructor(params: Partial<St.Label.ConstructorProps>) {
        super(params);
        // Decide the wrapping after the layout pass (changing it during allocation would queue a relayout there).
        this.connect('notify::allocation', () => {
            if (this._wrapIdle !== 0 || this._wrapKey === this._measureKey())
                return;
            this._wrapIdle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this._wrapIdle = 0;
                this._syncWrap();
                return GLib.SOURCE_REMOVE;
            });
        });
        this.connect('destroy', () => {
            if (this._wrapIdle)
                GLib.source_remove(this._wrapIdle);
            this._wrapIdle = 0;
        });
    }

    private _measureKey(): string {
        const ct = this.clutter_text;
        return `${ct.get_allocation_box().get_width()}\n${ct.text}\n${ct.font_name}`;
    }

    /** Wrap at words while every word fits the width; otherwise also inside words. */
    private _syncWrap(): void {
        const ct = this.clutter_text;
        if (!ct.get_stage())
            return;
        const key = this._measureKey();
        this._wrapKey = key;
        const width = ct.get_allocation_box().get_width();
        if (width <= 0)
            return;
        // a copy of the text's own layout (its font and attributes), unwrapped, measures one word at a time
        const layout = ct.get_layout()?.copy();
        if (!layout)
            return;
        layout.set_width(-1);
        layout.set_height(-1);
        layout.set_ellipsize(Pango.EllipsizeMode.NONE);
        const fits = (ct.text ?? '').split(/\s+/).every(word => {
            if (word === '')
                return true;
            layout.set_text(word, -1);
            return layout.get_pixel_size()[0] <= width;
        });
        const mode = fits ? Pango.WrapMode.WORD : Pango.WrapMode.WORD_CHAR;
        if (ct.line_wrap_mode !== mode)
            ct.line_wrap_mode = mode;
    }

    override vfunc_get_preferred_height(forWidth: number): [number, number] {
        const [, nat] = super.vfunc_get_preferred_height(forWidth);
        let pad = 0;
        try {
            const node = this.get_theme_node();
            pad = node.get_vertical_padding() + node.get_border_width(St.Side.TOP) + node.get_border_width(St.Side.BOTTOM);
        } catch {
            // no theme node yet (not on the stage): measure without padding
        }
        const height = Math.ceil(2 * Math.max(0, nat - pad) + pad);
        return [height, height];
    }
}

/**
 * One ellipsized line, or (multiLine) up to two wrapped lines, then an ellipsis.
 */
export function styleTileLabel(label: St.Label, multiLine: boolean): void {
    const ct = label.clutter_text;
    ct.ellipsize = Pango.EllipsizeMode.END;
    if (multiLine) {
        ct.line_alignment = Pango.Alignment.CENTER;
        ct.line_wrap = true;
        ct.line_wrap_mode = Pango.WrapMode.WORD;
        // a break inside a word (a word wider than the tile) gets no hyphen
        const attrs = new Pango.AttrList();
        attrs.insert(Pango.attr_insert_hyphens_new(false));
        ct.attributes = attrs;
    }
}

export function makeTileLabel(text: string, multiLine: boolean): St.Label {
    const props = {
        text,
        style_class: 'spawn-tile-label',
        x_align: Clutter.ActorAlign.CENTER,
        x_expand: true,
    };
    const label = multiLine ? new TwoLineLabel(props) : new St.Label(props);
    styleTileLabel(label, multiLine);
    return label;
}
