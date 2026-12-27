// SPDX-License-Identifier: GPL-2.0-or-later
// The desktop icons' settings: how they look, how they are sorted and what opens them.
import {comboRow, group, page, spinRow, subpage, switchRow} from './rows.js';

export function iconsPage(ctx) {
    const result = page('Desktop icons', 'user-desktop-symbolic', 'icons');

    const look = group(result, 'Icons');
    look.add(spinRow(ctx, 'icon-size', 'Icon size', {subtitle: 'In pixels', step: 8}));
    look.add(switchRow(ctx, 'show-home', 'Home folder', 'An icon for your own folder'));
    look.add(switchRow(ctx, 'show-trash', 'Trash', 'An icon for what you have thrown away'));

    const opening = group(result, 'Opening');
    opening.add(switchRow(ctx, 'single-click', 'Open with one click', 'Instead of two'));

    const order = group(result, 'Order');
    order.add(switchRow(ctx, 'keep-arranged', 'Keep arranged', 'Always sorted. You can’t put icons where you like'));
    order.add(comboRow(ctx, 'sort-by', 'Sort by', [['name', 'Name'], ['type', 'Type'], ['modified', 'Date changed']],
        'What “Keep arranged” goes by'));
    order.add(switchRow(ctx, 'folders-first', 'Folders first'));
    return subpage('Desktop icons', result);
}
