// SPDX-License-Identifier: GPL-2.0-or-later
// A list of menu items a person makes themselves: a name and a command each.
import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk';

import {moved, same} from '../shared/model.js';
import {actionRow, iconButton, resetButton} from './rows.js';

const SHOWN = {TERMINALSETTINGS: 'Opens your terminal'};

function edit(ctx, item, done) {
    const name = new Adw.EntryRow({title: 'Name', text: item?.title ?? '', activates_default: true});
    // The terminal item stores a placeholder that means nothing to a person: show it as empty.
    const terminal = item?.cmd === 'TERMINALSETTINGS';
    const command = new Adw.EntryRow({
        title: terminal ? 'Command (empty opens your terminal)' : 'Command',
        text: terminal ? '' : item?.cmd ?? '', activates_default: true,
    });
    const cmd = () => command.text.trim() || (terminal ? 'TERMINALSETTINGS' : '');
    const list = new Gtk.ListBox({selection_mode: Gtk.SelectionMode.NONE, css_classes: ['boxed-list']});
    list.append(name);
    list.append(command);
    const dialog = new Adw.AlertDialog({
        heading: item ? 'Change menu item' : 'Add menu item',
        body: 'The command is what would start the program in a terminal.',
        extra_child: list, content_width: 420,
    });
    dialog.add_response('cancel', 'Cancel');
    dialog.add_response('save', item ? 'Save' : 'Add');
    dialog.set_response_appearance('save', Adw.ResponseAppearance.SUGGESTED);
    dialog.default_response = 'save';
    dialog.close_response = 'cancel';
    const check = () => dialog.set_response_enabled('save', !!name.text.trim() && !!cmd());
    name.connect('changed', check);
    command.connect('changed', check);
    check();
    dialog.connect('response', (_d, response) => {
        if (response === 'save')
            done({title: name.text.trim(), cmd: cmd()});
    });
    dialog.present(ctx.window);
    // Straight into the name field's text, so that Tab goes on to the command.
    name.grab_focus();
}

/**
 * Fills `container` (a group or an expander row, through `add`/`remove`) with the items.
 * `read()` returns [{title, cmd}], `write(list)` stores it, `reset()` goes back to the default.
 */
export function commandList(ctx, {keys, title, add, remove, read, write, reset, byDefault}) {
    const undo = resetButton(title, reset);
    const plus = new Gtk.Button({
        child: new Adw.ButtonContent({icon_name: 'list-add-symbolic', label: 'Add item'}),
        valign: Gtk.Align.CENTER, css_classes: ['flat'],
    });
    plus.connect('clicked', () => edit(ctx, null, item => write([...read(), item])));
    const buttons = new Gtk.Box({spacing: 6});
    buttons.append(undo);
    buttons.append(plus);

    let rows = [];
    ctx.watch(keys, () => {
        const items = read();
        rows.forEach(row => remove(row));
        rows = items.map((item, i) => {
            const row = actionRow(item.title, SHOWN[item.cmd] ?? item.cmd);
            const up = iconButton('go-up-symbolic', `Move ${item.title} up`);
            const down = iconButton('go-down-symbolic', `Move ${item.title} down`);
            const change = iconButton('document-edit-symbolic', `Change ${item.title}`);
            const drop = iconButton('user-trash-symbolic', `Remove ${item.title}`);
            up.sensitive = i > 0;
            down.sensitive = i < items.length - 1;
            up.connect('clicked', () => write(moved(read(), i, i - 1)));
            down.connect('clicked', () => write(moved(read(), i, i + 1)));
            change.connect('clicked', () => edit(ctx, item,
                next => write(read().map((e, n) => n === i ? next : e))));
            drop.connect('clicked', () => write(read().filter((_e, n) => n !== i)));
            for (const button of [up, down, change, drop])
                row.add_suffix(button);
            row.activatable_widget = change;
            add(row);
            return row;
        });
        undo.visible = !same(items, byDefault());
    });
    return buttons;
}
