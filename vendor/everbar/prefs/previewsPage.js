// SPDX-License-Identifier: GPL-2.0-or-later
// The "Previews" page: the small pictures of an app's windows.
import {WEIGHTS} from './appsPage.js';
import {
    colorRow, comboRow, expanderRow, group, page, sensitiveWhen, spinRow, switchRow, visibleWhen,
} from './rows.js';

export function previewsPage(ctx) {
    const {settings} = ctx;
    const result = page('Previews', 'focus-windows-symbolic', 'previews');
    const shownWhen = (widget, key) => visibleWhen(ctx, widget, [key], s => s.get_boolean(key));
    const onlyWithPreviews = widget =>
        sensitiveWhen(ctx, widget, ['show-window-previews'], s => s.get_boolean('show-window-previews'));
    const ms = {subtitle: 'In milliseconds', step: 50};

    const main = group(result, 'Window previews');
    main.add(switchRow(ctx, 'show-window-previews', 'Show previews when you point at an app'));

    const behaviour = onlyWithPreviews(group(result, 'Behaviour'));
    behaviour.add(spinRow(ctx, 'show-window-previews-timeout', 'Wait before showing', ms));
    behaviour.add(switchRow(ctx, 'preview-middle-click-close', 'Middle-click a preview to close its window'));
    const timing = expanderRow('Closing and animation');
    timing.add_row(spinRow(ctx, 'leave-timeout', 'Stay after the pointer leaves', ms));
    timing.add_row(switchRow(ctx, 'window-preview-hide-immediate-click', 'Hide at once when you click the icon'));
    timing.add_row(spinRow(ctx, 'window-preview-animation-time', 'Animation time', ms));
    behaviour.add(timing);

    const size = onlyWithPreviews(group(result, 'Size and background'));
    size.add(spinRow(ctx, 'window-preview-size', 'Preview size', {subtitle: 'Height in pixels; the width with the bar at the side', step: 10}));
    const shape = expanderRow('Shape and spacing');
    shape.add_row(switchRow(ctx, 'window-preview-fixed-x', 'Same width for all'));
    shape.add_row(switchRow(ctx, 'window-preview-fixed-y', 'Same height for all'));
    shape.add_row(spinRow(ctx, 'window-preview-aspect-ratio-x', 'Shape: width', {subtitle: '16 and 9 is a wide screen'}));
    shape.add_row(spinRow(ctx, 'window-preview-aspect-ratio-y', 'Shape: height'));
    shape.add_row(spinRow(ctx, 'window-preview-padding', 'Space around a preview', {subtitle: 'In pixels'}));
    size.add(shape);
    size.add(switchRow(ctx, 'preview-use-custom-opacity', 'Your own background opacity'));
    size.add(shownWhen(spinRow(ctx, 'preview-custom-opacity', 'Background opacity', {subtitle: 'In percent', step: 5}),
        'preview-use-custom-opacity'));

    const title = onlyWithPreviews(group(result, 'Titles'));
    title.add(switchRow(ctx, 'window-preview-show-title', 'Show window titles'));
    const places = [['TOP', 'Above the preview'], ['BOTTOM', 'Below the preview']];
    title.add(comboRow(ctx, 'window-preview-title-position', 'Title and close button', places));
    title.add(switchRow(ctx, 'window-preview-manual-styling', 'Your own title style'));
    const style = expanderRow('Title style');
    style.add_row(colorRow(ctx, 'window-preview-title-font-color', 'Text colour', {alpha: true}));
    style.add_row(spinRow(ctx, 'window-preview-title-font-size', 'Text size', {subtitle: 'In pixels'}));
    style.add_row(comboRow(ctx, 'window-preview-title-font-weight', 'Text weight', WEIGHTS));
    style.add_row(switchRow(ctx, 'window-preview-use-custom-icon-size', 'Your own icon size'));
    style.add_row(sensitiveWhen(ctx,
        spinRow(ctx, 'window-preview-custom-icon-size', 'Icon size', {subtitle: 'In pixels'}),
        ['window-preview-use-custom-icon-size'], s => s.get_boolean('window-preview-use-custom-icon-size')));
    title.add(shownWhen(style, 'window-preview-manual-styling'));

    const peek = onlyWithPreviews(group(result, 'Peek'));
    peek.add(switchRow(ctx, 'peek-mode', 'Peek at a window',
        'Keep pointing at a preview to see that window where it is'));
    peek.add(shownWhen(spinRow(ctx, 'enter-peek-mode-timeout', 'Wait before peeking', ms), 'peek-mode'));
    peek.add(shownWhen(spinRow(ctx, 'peek-mode-opacity', 'How visible other windows stay',
        {subtitle: 'In percent', step: 5, factor: 100 / 255}), 'peek-mode'));
    return result;
}
