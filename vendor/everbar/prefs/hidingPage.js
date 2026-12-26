// SPDX-License-Identifier: GPL-2.0-or-later
// "When and how it hides": everything about hiding the bar.
import Adw from 'gi://Adw';

import {shortcutRow} from './shortcutRow.js';
import {addReset, comboRow, group, page, resetButton, sensitiveWhen, spinRow, subpage, switchRow} from './rows.js';

export const PROXIMITY = [
    ['FOCUSED_WINDOWS', 'The window in use'],
    ['MAXIMIZED_WINDOWS', 'Maximized windows'],
    ['ALL_WINDOWS', 'Any window'],
];

export function hidingPage(ctx) {
    const result = page('When and how it hides', 'view-reveal-symbolic', 'hiding');
    const on = key => [[key], s => s.get_boolean(key)];
    const when = (widget, key) => sensitiveWhen(ctx, widget, ...on(key));

    const windows = group(result, 'When it hides');
    windows.add(switchRow(ctx, 'intellihide-hide-from-windows', 'Only when a window needs the space',
        'Otherwise the bar stays hidden until you call for it'));
    windows.add(when(comboRow(ctx, 'intellihide-behaviour', 'Which windows it makes way for', PROXIMITY),
        'intellihide-hide-from-windows'));
    windows.add(switchRow(ctx, 'intellihide-hide-from-monitor-windows', 'Whenever a window is on the same screen'));
    windows.add(switchRow(ctx, 'intellihide-only-secondary', 'Only on your other screens',
        'The bar on the main screen always stays'));
    windows.add(switchRow(ctx, 'intellihide-show-in-fullscreen', 'Let it show over full-screen windows'));
    windows.add(switchRow(ctx, 'intellihide-show-on-notification', 'Show it when an app has news'));

    const back = group(result, 'Bringing it back');
    back.add(switchRow(ctx, 'intellihide-use-pointer', 'Touch the screen edge with the pointer'));
    back.add(when(switchRow(ctx, 'intellihide-use-pointer-limit-size', 'Only the stretch of edge next to the bar'),
        'intellihide-use-pointer'));
    back.add(when(switchRow(ctx, 'intellihide-use-pressure', 'Push against the edge',
        'A light touch is not enough'), 'intellihide-use-pointer'));
    const pressure = [['intellihide-use-pointer', 'intellihide-use-pressure'],
        s => s.get_boolean('intellihide-use-pointer') && s.get_boolean('intellihide-use-pressure')];
    back.add(sensitiveWhen(ctx, spinRow(ctx, 'intellihide-pressure-threshold', 'How hard to push',
        {subtitle: 'In pixels of movement', step: 10}), ...pressure));
    back.add(sensitiveWhen(ctx, spinRow(ctx, 'intellihide-pressure-time', 'Time to push that far',
        {subtitle: 'In milliseconds', step: 100}), ...pressure));
    back.add(switchRow(ctx, 'intellihide-revealed-hover', 'Stay while the pointer is on it'));
    back.add(when(switchRow(ctx, 'intellihide-revealed-hover-limit-size', 'Only along the bar’s own length'),
        'intellihide-revealed-hover'));

    const shortcut = group(result, 'Keyboard');
    shortcut.add(shortcutRow(ctx, 'intellihide-key-toggle', 'Show the bar and keep it'));
    // Stored as -1 (forget) or 0 / 1 (remember, and which way the bar was left).
    const remember = new Adw.SwitchRow({
        title: 'Remember it after a restart', subtitle: 'If you kept the bar with the shortcut, it stays kept',
    });
    const reset = resetButton(remember.title, () => ctx.settings.reset('intellihide-persisted-state'));
    addReset(remember, reset);
    ctx.watch(['intellihide-persisted-state'], () => {
        remember.active = ctx.settings.get_int('intellihide-persisted-state') > -1;
        reset.visible = remember.active;
    });
    remember.connect('notify::active', () => {
        if (remember.active !== ctx.settings.get_int('intellihide-persisted-state') > -1)
            ctx.settings.set_int('intellihide-persisted-state', remember.active ? 0 : -1);
    });
    shortcut.add(remember);

    const timing = group(result, 'Timing', 'In milliseconds. 1000 is one second.');
    timing.add(spinRow(ctx, 'intellihide-reveal-delay', 'Wait before showing', {step: 50}));
    timing.add(spinRow(ctx, 'intellihide-close-delay', 'Wait before hiding', {step: 50}));
    timing.add(spinRow(ctx, 'intellihide-animation-time', 'Slide animation', {step: 50}));
    timing.add(spinRow(ctx, 'intellihide-enable-start-delay', 'Wait after you log in', {step: 500}));

    return subpage('When and how it hides', result);
}
