// SPDX-License-Identifier: GPL-2.0-or-later
// A row that shows a keyboard shortcut and lets the person press a new one.
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gtk from 'gi://Gtk';

import {actionRow, addReset, isChanged, label, resetButton} from './rows.js';

function capture(ctx, key, title) {
    const page = new Adw.StatusPage({
        icon_name: 'input-keyboard-symbolic',
        title: 'Press the new keys',
        description: 'Hold Super, Ctrl or Alt and press a key.\nBackspace removes the shortcut. Escape cancels.',
    });
    page.add_css_class('compact');
    // Something in the dialog has to hold the focus, or GTK sends it no key presses.
    const remove = new Gtk.Button({label: 'Remove shortcut', halign: Gtk.Align.CENTER, css_classes: ['pill']});
    page.child = remove;
    const view = new Adw.ToolbarView({content: page});
    view.add_top_bar(new Adw.HeaderBar());
    const dialog = new Adw.Dialog({
        title, child: view, content_width: 440, content_height: 420, width_request: 400, focus_widget: remove,
    });
    remove.connect('clicked', () => {
        ctx.settings.set_strv(key, []);
        dialog.close();
    });

    const keys = new Gtk.EventControllerKey({propagation_phase: Gtk.PropagationPhase.CAPTURE});
    keys.connect('key-pressed', (_c, keyval, _code, state) => {
        const mods = state & Gtk.accelerator_get_default_mod_mask();
        // These work the button, as anywhere else.
        if (!mods && [Gdk.KEY_Tab, Gdk.KEY_Return, Gdk.KEY_space].includes(keyval))
            return Gdk.EVENT_PROPAGATE;
        if (!mods && keyval === Gdk.KEY_Escape) {
            dialog.close();
        } else if (!mods && keyval === Gdk.KEY_BackSpace) {
            ctx.settings.set_strv(key, []);
            dialog.close();
        } else {
            const lower = Gdk.keyval_to_lower(keyval);
            const isFunctionKey = keyval >= Gdk.KEY_F1 && keyval <= Gdk.KEY_F35;
            // A letter on its own, or with Shift, would be lost for typing.
            const enough = mods & ~Gdk.ModifierType.SHIFT_MASK || isFunctionKey;
            if (enough && Gtk.accelerator_valid(lower, mods)) {
                ctx.settings.set_strv(key, [Gtk.accelerator_name(lower, mods)]);
                dialog.close();
            }
        }
        return Gdk.EVENT_STOP;
    });
    dialog.add_controller(keys);
    dialog.present(ctx.window);
}

export function shortcutRow(ctx, key, title, subtitle = '') {
    const row = actionRow(title, subtitle);
    const shown = new Adw.ShortcutLabel({disabled_text: 'None', valign: Gtk.Align.CENTER});
    const change = new Gtk.Button({label: 'Change', valign: Gtk.Align.CENTER});
    label(change, `Change shortcut: ${title}`);
    row.add_suffix(shown);
    row.add_suffix(change);
    row.activatable_widget = change;
    change.connect('clicked', () => capture(ctx, key, title));
    const button = resetButton(title, () => ctx.settings.reset(key));
    addReset(row, button);
    ctx.watch([key], () => {
        shown.accelerator = ctx.settings.get_strv(key)[0] ?? '';
        button.visible = isChanged(ctx.settings, key);
    });
    return row;
}
