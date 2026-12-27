// SPDX-License-Identifier: GPL-2.0-or-later
// Puts a style class on a widget, or takes it off. No GNOME imports.
export function setClass(widget, name, on) {
    widget[on ? 'add_style_class_name' : 'remove_style_class_name'](name);
}

/** Several at once, {name: on}: GNOME styles the widget and everything in it again once, not for each of them. */
export function setClasses(widget, classes) {
    const before = widget.style_class ?? '';
    const names = new Set(before.split(' ').filter(Boolean));
    for (const [name, on] of Object.entries(classes))
        names[on ? 'add' : 'delete'](name);
    const after = [...names].join(' ');
    if (after !== before)
        widget.style_class = after;
}
