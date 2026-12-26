// SPDX-License-Identifier: GPL-2.0-or-later
// The "Apps" page: which apps are on the bar and how their icons look and behave.
import {hoverAnimationRows} from './hoverAnimation.js';
import {
    colorRow, comboRow, expanderRow, group, page, sensitiveWhen, spinRow, switchRow, visibleWhen,
} from './rows.js';

const MARKS = [
    ['PILL', 'Pill'], ['DOTS', 'Dots'], ['SQUARES', 'Squares'], ['DASHES', 'Dashes'],
    ['SEGMENTED', 'Segments'], ['CILIORA', 'Line and dots'], ['METRO', 'Metro'], ['SOLID', 'Solid line'],
];

export const WEIGHTS = [
    ['inherit', 'Theme’s'], ['lighter', 'Lighter'], ['normal', 'Normal'], ['bold', 'Bold'], ['bolder', 'Bolder'],
];

export function appsPage(ctx) {
    const result = page('Apps', 'view-app-grid-symbolic', 'apps');
    const when = (widget, key, value = true) =>
        sensitiveWhen(ctx, widget, [key], s => s.get_boolean(key) === value);
    const multi = widget => {
        ctx.onScreens(() => {
            widget.visible = ctx.screens.length !== 1;
        });
        return widget;
    };

    const which = group(result, 'Which apps');
    which.add(switchRow(ctx, 'show-favorites', 'Show pinned apps'));
    which.add(multi(when(switchRow(ctx, 'show-favorites-all-monitors', 'Pinned apps on every screen'),
        'show-favorites')));
    which.add(switchRow(ctx, 'show-running-apps', 'Show running apps'));
    which.add(switchRow(ctx, 'taskbar-locked', 'Lock pinned apps in place', 'They can’t be dragged around'));
    which.add(switchRow(ctx, 'isolate-workspaces', 'Only windows on this workspace'));
    which.add(multi(switchRow(ctx, 'isolate-monitors', 'Only windows on this screen',
        'Each bar shows the windows of its own screen')));
    which.add(multi(when(switchRow(ctx, 'isolate-monitors-with-single-panel',
        'Also when only one screen has a bar'), 'isolate-monitors')));

    const grouping = group(result, 'Windows on the bar');
    const names = s => s.get_boolean('show-window-titles');
    grouping.add(switchRow(ctx, 'show-window-titles', 'Show window names',
        'Every window gets its own button with its name. Off: just icons'));
    const look = expanderRow('Size and colour of the names');
    look.add_row(switchRow(ctx, 'group-apps-use-fixed-width', 'Same width for every name'));
    look.add_row(spinRow(ctx, 'group-apps-label-max-width', 'Widest name', {subtitle: 'In pixels', step: 10}));
    look.add_row(spinRow(ctx, 'group-apps-label-font-size', 'Text size', {subtitle: 'In pixels'}));
    look.add_row(comboRow(ctx, 'group-apps-label-font-weight', 'Text weight', WEIGHTS));
    look.add_row(colorRow(ctx, 'group-apps-label-font-color', 'Text colour', {alpha: true}));
    look.add_row(colorRow(ctx, 'group-apps-label-font-color-minimized', 'Text colour when minimized', {alpha: true}));
    grouping.add(visibleWhen(ctx, look, ['show-window-titles'], names));
    grouping.add(visibleWhen(ctx, switchRow(ctx, 'group-apps', 'One icon per app', 'Off: an icon for every window'),
        ['show-window-titles'], s => !names(s)));
    const separate = widget => visibleWhen(ctx, widget, ['show-window-titles', 'group-apps'],
        s => names(s) || !s.get_boolean('group-apps'));
    grouping.add(separate(switchRow(ctx, 'group-apps-use-launchers', 'Keep pinned apps as starters',
        'Pinned icons stay where they are and only open apps')));
    grouping.add(separate(switchRow(ctx, 'group-apps-underline-unfocused', 'Mark windows in the background too')));

    const icons = group(result, 'Icons');
    icons.add(comboRow(ctx, 'appicon-style', 'Icon colours',
        [['NORMAL', 'Full colour'], ['SYMBOLIC', 'Simple one-colour'], ['GRAYSCALE', 'Black and white']]));
    icons.add(spinRow(ctx, 'appicon-margin', 'Space between icons', {subtitle: 'In pixels'}));
    icons.add(spinRow(ctx, 'appicon-padding', 'Space around each icon', {subtitle: 'In pixels. More space means smaller icons'}));
    icons.add(switchRow(ctx, 'show-tooltip', 'Show an app’s name when you point at it'));
    icons.add(switchRow(ctx, 'animate-window-launch', 'Animate an icon while its app starts'));
    icons.add(switchRow(ctx, 'progress-show-count', 'Show notification counts', 'A small number on the app’s icon'));
    icons.add(switchRow(ctx, 'progress-show-bar', 'Show progress', 'Such as a download or a file copy'));

    const marks = group(result, 'Marks for running apps');
    marks.add(comboRow(ctx, 'dot-style-focused', 'App in use', MARKS));
    marks.add(comboRow(ctx, 'dot-style-unfocused', 'Other apps', MARKS));
    const markLook = expanderRow('Position, size and colours');
    markLook.add_row(comboRow(ctx, 'dot-position', 'Side of the icon',
        [['BOTTOM', 'Bottom'], ['TOP', 'Top'], ['LEFT', 'Left'], ['RIGHT', 'Right']]));
    markLook.add_row(spinRow(ctx, 'dot-size', 'Thickness', {subtitle: 'In pixels'}));
    markLook.add_row(switchRow(ctx, 'animate-app-switch', 'Animate changes'));
    markLook.add_row(switchRow(ctx, 'dot-color-dominant', 'Match each app’s icon colour'));
    markLook.add_row(switchRow(ctx, 'dot-color-override', 'Use your own colours',
        'These win over the icon colour'));
    markLook.add_row(visibleWhen(ctx,
        switchRow(ctx, 'dot-color-unfocused-different', 'Other colours for apps in the background'),
        ['dot-color-override'], s => s.get_boolean('dot-color-override')));
    const windows = ['1 window', '2 windows', '3 windows', '4 or more windows'];
    windows.forEach((text, i) => markLook.add_row(visibleWhen(ctx,
        colorRow(ctx, `dot-color-${i + 1}`, `Colour with ${text}`),
        ['dot-color-override'], s => s.get_boolean('dot-color-override'))));
    windows.forEach((text, i) => markLook.add_row(visibleWhen(ctx,
        colorRow(ctx, `dot-color-unfocused-${i + 1}`, `Background app with ${text}`),
        ['dot-color-override', 'dot-color-unfocused-different'],
        s => s.get_boolean('dot-color-override') && s.get_boolean('dot-color-unfocused-different'))));
    marks.add(markLook);

    const front = group(result, 'Highlights');
    front.add(switchRow(ctx, 'focus-highlight', 'Light up the app in use'));
    const focus = expanderRow('Colour of the app in use');
    focus.add_row(switchRow(ctx, 'focus-highlight-dominant', 'Match the app’s icon colour'));
    focus.add_row(sensitiveWhen(ctx, colorRow(ctx, 'focus-highlight-color', 'Colour'),
        ['focus-highlight-dominant'], s => !s.get_boolean('focus-highlight-dominant')));
    focus.add_row(spinRow(ctx, 'focus-highlight-opacity', 'Strength', {subtitle: 'In percent', step: 5}));
    front.add(when(focus, 'focus-highlight'));
    front.add(switchRow(ctx, 'highlight-appicon-hover', 'Light up the icon under the pointer'));
    const hover = expanderRow('Pointer highlight colours and corners');
    hover.add_row(when(colorRow(ctx, 'highlight-appicon-hover-background-color', 'Colour under the pointer',
        {alpha: true}), 'highlight-appicon-hover'));
    hover.add_row(when(colorRow(ctx, 'highlight-appicon-pressed-background-color', 'Colour while pressed',
        {alpha: true}), 'highlight-appicon-hover'));
    hover.add_row(spinRow(ctx, 'highlight-appicon-hover-border-radius', 'Corner roundness',
        {subtitle: 'In pixels'}));
    front.add(hover);

    const motion = group(result, 'Movement');
    motion.add(switchRow(ctx, 'animate-appicon-hover', 'Move the icon under the pointer'));
    const movement = expanderRow('How icons move');
    hoverAnimationRows(ctx, movement);
    motion.add(when(movement, 'animate-appicon-hover'));
    return result;
}
