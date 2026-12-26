// SPDX-License-Identifier: GPL-2.0-or-later
// The "Look" page: the bar's background, border, corners and the text of its system items.
import {PROXIMITY} from './hidingPage.js';
import {
    colorRow, comboRow, expanderRow, group, page, sensitiveWhen, spinRow, switchRow, visibleWhen,
} from './rows.js';

export function lookPage(ctx) {
    const result = page('Look', 'preferences-desktop-appearance-symbolic', 'look');
    const shownWhen = (widget, key) => visibleWhen(ctx, widget, [key], s => s.get_boolean(key));
    const when = (widget, key) => sensitiveWhen(ctx, widget, [key], s => s.get_boolean(key));
    const percent = {factor: 100, step: 5, subtitle: 'In percent. 0 is fully see-through'};

    const background = group(result, 'Background', 'Left alone, the bar follows your theme.');
    background.add(switchRow(ctx, 'trans-use-custom-bg', 'Your own colour'));
    background.add(shownWhen(colorRow(ctx, 'trans-bg-color', 'Background colour'), 'trans-use-custom-bg'));
    background.add(switchRow(ctx, 'trans-use-custom-opacity', 'Your own see-through level'));
    background.add(shownWhen(spinRow(ctx, 'trans-panel-opacity', 'Opacity', percent), 'trans-use-custom-opacity'));

    background.add(switchRow(ctx, 'trans-use-dynamic-opacity', 'Change when a window comes close'));
    const near = expanderRow('When a window is close');
    near.add_row(spinRow(ctx, 'trans-dynamic-anim-target', 'Opacity then', percent));
    near.add_row(comboRow(ctx, 'trans-dynamic-behavior', 'Which windows count', PROXIMITY));
    near.add_row(spinRow(ctx, 'trans-dynamic-distance', 'How close', {subtitle: 'In pixels', step: 5}));
    near.add_row(spinRow(ctx, 'trans-dynamic-anim-time', 'Fade time', {subtitle: 'In milliseconds', step: 50}));
    background.add(shownWhen(near, 'trans-use-dynamic-opacity'));

    background.add(switchRow(ctx, 'trans-use-custom-gradient', 'Add a colour fade', 'A gradient over the background'));
    const gradient = expanderRow('Fade colours');
    gradient.add_row(colorRow(ctx, 'trans-gradient-top-color', 'First colour'));
    gradient.add_row(spinRow(ctx, 'trans-gradient-top-opacity', 'First colour’s opacity', percent));
    gradient.add_row(colorRow(ctx, 'trans-gradient-bottom-color', 'Second colour'));
    gradient.add_row(spinRow(ctx, 'trans-gradient-bottom-opacity', 'Second colour’s opacity', percent));
    background.add(shownWhen(gradient, 'trans-use-custom-gradient'));

    const border = group(result, 'Corners and border');
    border.add(comboRow(ctx, 'global-border-radius', 'Corner roundness', [
        [0, 'Square'], [1, 'Slightly round'], [2, 'Round'], [3, 'Rounder'], [4, 'Very round'], [5, 'Roundest'],
    ], 'For the bar and the items on it'));
    border.add(switchRow(ctx, 'trans-use-border', 'Border', 'A line along the side facing the screen'));
    border.add(shownWhen(spinRow(ctx, 'trans-border-width', 'Border thickness', {subtitle: 'In pixels'}),
        'trans-use-border'));
    border.add(shownWhen(switchRow(ctx, 'trans-border-use-custom-color', 'Your own border colour'),
        'trans-use-border'));
    const borderColour = colorRow(ctx, 'trans-border-custom-color', 'Border colour', {alpha: true});
    border.add(visibleWhen(ctx, borderColour, ['trans-use-border', 'trans-border-use-custom-color'],
        s => s.get_boolean('trans-use-border') && s.get_boolean('trans-border-use-custom-color')));

    const items = group(result, 'Clock, menus and system icons',
        '“Theme” leaves the size and spacing to your theme. All in pixels.');
    const end = expanderRow('At the end of the bar', 'Clock, quick settings and status icons');
    end.add_row(spinRow(ctx, 'tray-size', 'Text size', {themeValue: 0}));
    end.add_row(spinRow(ctx, 'tray-padding', 'Space around each item', {themeValue: -1}));
    end.add_row(spinRow(ctx, 'status-icon-padding', 'Space around each system icon', {themeValue: -1}));
    items.add(end);
    const start = expanderRow('At the start of the bar', 'Activities and left-side menus');
    start.add_row(spinRow(ctx, 'leftbox-size', 'Text size', {themeValue: 0}));
    start.add_row(spinRow(ctx, 'leftbox-padding', 'Space around each item', {themeValue: -1}));
    items.add(start);
    return result;
}
