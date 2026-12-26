// SPDX-License-Identifier: GPL-2.0-or-later
// Small building blocks: rows bound to a setting. Every one gets a reset button that shows
// only while the value differs from its default.
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

export const escape = text => GLib.markup_escape_text(text, -1);

export function label(widget, text) {
    widget.update_property([Gtk.AccessibleProperty.LABEL], [text]);
    return widget;
}

export function isChanged(settings, key) {
    const value = settings.get_user_value(key);
    return value !== null && !value.equal(settings.get_default_value(key));
}

export function group(page, title = '', description = '') {
    const box = new Adw.PreferencesGroup({title: escape(title), description: escape(description)});
    page.add(box);
    return box;
}

export function page(title, iconName, name) {
    return new Adw.PreferencesPage({title, icon_name: iconName, name});
}

export function actionRow(title, subtitle = '') {
    return new Adw.ActionRow({title, subtitle, use_markup: false});
}

export function expanderRow(title, subtitle = '') {
    return new Adw.ExpanderRow({title, subtitle, use_markup: false});
}

export function iconButton(iconName, description) {
    const button = new Gtk.Button({
        icon_name: iconName, tooltip_text: description, valign: Gtk.Align.CENTER, css_classes: ['flat'],
    });
    return label(button, description);
}

export function resetButton(title, reset) {
    const button = iconButton('edit-undo-symbolic', `Reset “${title}” to default`);
    button.visible = false;
    button.connect('clicked', () => reset());
    return button;
}

/** Puts a reset button before the row's other controls. */
export function addReset(row, button) {
    row.add_suffix(button);
    button.get_parent().reorder_child_after(button, null);
}

/** The usual reset: shows while any of `keys` differs from its default. */
function bindReset(ctx, row, keys, title) {
    const button = resetButton(title, () => keys.forEach(k => ctx.settings.reset(k)));
    addReset(row, button);
    ctx.watch(keys, () => {
        button.visible = keys.some(k => isChanged(ctx.settings, k));
    });
}

export function sensitiveWhen(ctx, widget, keys, test) {
    ctx.watch(keys, () => {
        widget.sensitive = test(ctx.settings);
    });
    return widget;
}

export function visibleWhen(ctx, widget, keys, test) {
    ctx.watch(keys, () => {
        widget.visible = test(ctx.settings);
    });
    return widget;
}

export function switchRow(ctx, key, title, subtitle = '') {
    const row = new Adw.SwitchRow({title, subtitle, use_markup: false});
    ctx.watch([key], () => {
        row.active = ctx.settings.get_boolean(key);
    });
    row.connect('notify::active', () => {
        if (row.active !== ctx.settings.get_boolean(key))
            ctx.settings.set_boolean(key, row.active);
    });
    bindReset(ctx, row, [key], title);
    return row;
}

/**
 * A number row without any binding: `set(value)` shows a value, `onChange(value)` hears
 * what the person picks. `themeValue` is shown as a word, “Theme” or `themeName`.
 */
export function numberRow({title, subtitle = '', min, max, step = 1, digits = 0, themeValue, themeName = 'Theme'}, onChange) {
    const themed = themeValue !== undefined;
    const adjustment = new Gtk.Adjustment({lower: min, upper: max, step_increment: step, page_increment: step * 10});
    const row = new Adw.SpinRow({
        title, subtitle, use_markup: false, adjustment, digits, numeric: !themed,
    });
    if (themed) {
        row.width_chars = 6;
        row.connect('output', () => {
            if (row.value !== themeValue)
                return false;
            row.text = themeName;
            return true;
        });
    }
    let showing = false;
    row.connect('notify::value', () => {
        if (!showing)
            onChange(row.value);
    });
    const set = value => {
        showing = true;
        adjustment.lower = Math.min(min, value);
        adjustment.upper = Math.max(max, value);
        if (row.value !== value)
            row.value = value;
        showing = false;
    };
    return {row, set};
}

/** The same with a slider, for something to try out by eye. */
export function sliderRow({title, subtitle = '', min, max, step = 1, unit = ''}, onChange) {
    const row = actionRow(title, subtitle);
    const adjustment = new Gtk.Adjustment({lower: min, upper: max, step_increment: step, page_increment: step * 5});
    const scale = new Gtk.Scale({
        adjustment, digits: 0, draw_value: false, width_request: 180, valign: Gtk.Align.CENTER,
    });
    // The slider's own number would touch its knob at the end.
    const number = new Gtk.Label({
        xalign: 1, width_chars: 6, margin_start: 6, css_classes: ['numeric', 'dimmed'],
    });
    const showNumber = () => {
        number.label = `${Math.round(scale.get_value())}${unit}`;
        scale.update_property([Gtk.AccessibleProperty.VALUE_TEXT], [number.label]);
    };
    // Scrolling the page must not change a setting on the way.
    const controllers = scale.observe_controllers();
    for (let i = 0; i < controllers.get_n_items(); i++) {
        const controller = controllers.get_item(i);
        if (controller instanceof Gtk.EventControllerScroll)
            controller.propagation_phase = Gtk.PropagationPhase.NONE;
    }
    label(scale, title);
    row.add_suffix(scale);
    row.add_suffix(number);
    let showing = false;
    // The slider itself moves in steps, so it is always where the setting is.
    scale.connect('change-value', (_s, _scroll, to) => {
        scale.set_value(Math.max(min, Math.min(max, min + Math.round((to - min) / step) * step)));
        return true;
    });
    scale.connect('value-changed', () => {
        showNumber();
        if (!showing)
            onChange(Math.round(scale.get_value()));
    });
    const set = value => {
        showing = true;
        adjustment.lower = Math.min(min, value);
        adjustment.upper = Math.max(max, value);
        scale.set_value(value);
        showNumber();
        showing = false;
    };
    return {row, set};
}

/**
 * A number setting (integer or decimal). `factor` turns a stored 0.8 into a shown 80, `offset` a stored 1 into a
 * shown 0 when it is 1.
 */
export function spinRow(ctx, key, title, options = {}) {
    const {settings} = ctx;
    const schemaKey = settings.settings_schema.get_key(key);
    const decimal = schemaKey.get_value_type().dup_string() === 'd';
    const {factor = 1, offset = 0} = options;
    let {min, max} = options;
    const [kind, bounds] = schemaKey.get_range().recursiveUnpack();
    if (kind === 'range') {
        min ??= bounds[0] * factor - offset;
        max ??= bounds[1] * factor - offset;
    }
    const read = () => {
        const stored = decimal ? settings.get_double(key) : settings.get_int(key);
        return Math.round((stored * factor - offset) * 1000) / 1000;
    };
    const {row, set} = numberRow({...options, title, min: min ?? 0, max: max ?? 9999}, value => {
        if (Math.abs(value - read()) < 1e-6)
            return;
        if (decimal)
            settings.set_double(key, Math.round((value + offset) / factor * 1000) / 1000);
        else
            settings.set_int(key, Math.round((value + offset) / factor));
    });
    // Rounding the shown value must not write it back.
    ctx.watch([key], () => set(options.digits ? read() : Math.round(read())));
    bindReset(ctx, row, [key], title);
    return row;
}

/** A choice row without any binding. choices: [[value, label]]. */
export function choiceRow({title, subtitle = ''}, onChange) {
    const row = new Adw.ComboRow({title, subtitle, use_markup: false});
    let values = [];
    let showing = false;
    row.connect('notify::selected', () => {
        if (!showing && row.selected < values.length)
            onChange(values[row.selected]);
    });
    const set = (value, choices) => {
        showing = true;
        if (choices) {
            const next = choices.map(c => c[0]);
            const names = choices.map(c => c[1]);
            const model = row.model;
            const unchanged = model && model.get_n_items() === names.length &&
                names.every((n, i) => model.get_string(i) === n);
            values = next;
            if (!unchanged)
                row.model = Gtk.StringList.new(names);
        }
        const index = values.indexOf(value);
        row.selected = index < 0 ? Gtk.INVALID_LIST_POSITION : index;
        showing = false;
    };
    return {row, set};
}

const GETTERS = {i: 'int', u: 'uint'};

/** A choice between values of a text or integer setting. */
export function comboRow(ctx, key, title, choices, subtitle = '') {
    const {settings} = ctx;
    const type = GETTERS[settings.settings_schema.get_key(key).get_value_type().dup_string()] ?? 'string';
    const {row, set} = choiceRow({title, subtitle}, value => settings[`set_${type}`](key, value));
    ctx.watch([key], () => set(settings[`get_${type}`](key), choices));
    bindReset(ctx, row, [key], title);
    return row;
}

const hex = n => Math.round(n * 255).toString(16).padStart(2, '0');

function colorText(rgba, alpha) {
    if (!alpha)
        return `#${hex(rgba.red)}${hex(rgba.green)}${hex(rgba.blue)}`;
    const [r, g, b] = [rgba.red, rgba.green, rgba.blue].map(n => Math.round(n * 255));
    return `rgba(${r},${g},${b},${Math.round(rgba.alpha * 100) / 100})`;
}

/**
 * A colour setting. With `alpha` it can be see-through. An empty value means the theme's
 * colour; the reset button brings that back.
 */
export function colorRow(ctx, key, title, {subtitle = '', alpha = false} = {}) {
    const {settings} = ctx;
    const row = actionRow(title, subtitle);
    const button = new Gtk.ColorDialogButton({
        dialog: new Gtk.ColorDialog({title, with_alpha: alpha}), valign: Gtk.Align.CENTER,
    });
    label(button, title);
    const theme = new Gtk.Label({label: 'Theme’s colour', css_classes: ['dim-label']});
    row.add_suffix(theme);
    row.add_suffix(button);
    row.activatable_widget = button;
    let showing = false;
    ctx.watch([key], () => {
        const value = settings.get_string(key);
        const rgba = new Gdk.RGBA();
        theme.visible = value === '';
        if (!value || !rgba.parse(value))
            rgba.parse(alpha ? 'rgba(128,128,128,0)' : '#808080');
        showing = true;
        button.rgba = rgba;
        showing = false;
    });
    button.connect('notify::rgba', () => {
        if (!showing)
            settings.set_string(key, colorText(button.rgba, alpha));
    });
    bindReset(ctx, row, [key], title);
    return row;
}

/** A button row that opens `subpage` (an Adw.NavigationPage made when first asked for). */
export function subpageRow(ctx, title, subtitle, makePage) {
    const row = actionRow(title, subtitle);
    row.add_suffix(new Gtk.Image({icon_name: 'go-next-symbolic'}));
    row.activatable = true;
    let subpage = null;
    row.connect('activated', () => {
        subpage ??= makePage();
        ctx.window.push_subpage(subpage);
    });
    return row;
}

/** A page that opens on top of the window, with a back button. */
export function subpage(title, content) {
    const view = new Adw.ToolbarView({content});
    view.add_top_bar(new Adw.HeaderBar());
    return new Adw.NavigationPage({title, child: view});
}
