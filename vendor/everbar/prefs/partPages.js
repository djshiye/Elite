// SPDX-License-Identifier: GPL-2.0-or-later
// The settings of keep awake, window snapping and the system monitor.
import {comboRow, group, page, sensitiveWhen, spinRow, subpage, switchRow} from './rows.js';
import {shortcutRow} from './shortcutRow.js';

const LAYOUTS = [
    ['quarters', 'Four quarters'], ['halves', 'Two halves'], ['thirds', 'Three columns'], ['wide-middle', 'Wide middle'],
    ['main-and-two', 'One large, two small'], ['two-thirds', 'Two thirds and one'],
];

export function awakePage(ctx) {
    const result = page('Keep awake', 'preferences-system-symbolic', 'keep-awake');
    const rows = group(result, 'While it is on', 'Turn it on in Quick Settings. It takes a break while the screen is locked.');
    rows.add(switchRow(ctx, 'keep-screen-on', 'Keep the screen on', 'Off: the computer doesn’t sleep, but the screen may go dark'));
    rows.add(switchRow(ctx, 'show-indicator', 'Icon on the bar'));
    const auto = group(result, 'By itself');
    auto.add(switchRow(ctx, 'when-fullscreen', 'While an app fills the screen', 'For films, games and talks'));
    const keys = group(result, 'Keys');
    keys.add(shortcutRow(ctx, 'toggle-shortcut', 'Turn it on and off'));
    return subpage('Keep awake', result);
}

export function snapPage(ctx) {
    const result = page('Window snapping', 'view-grid-symbolic', 'window-snap');
    const drag = group(result, 'Dragging', 'GNOME’s own halves at the sides and full size at the top stay as they are.');
    drag.add(switchRow(ctx, 'corners', 'Corners', 'Drag a window into a corner for a quarter of the screen'));
    drag.add(switchRow(ctx, 'zones', 'Zones', 'Hold a key while you drag, then let go over a zone'));
    const withZones = row => sensitiveWhen(ctx, row, ['zones'], s => s.get_boolean('zones'));
    drag.add(withZones(comboRow(ctx, 'zone-key', 'Key for zones', [[0, 'Ctrl'], [1, 'Shift'], [2, 'None, always show them']])));
    const look = group(result, 'Layout');
    look.add(comboRow(ctx, 'layout', 'Zones', LAYOUTS, 'On a screen that stands upright they are turned'));
    look.add(spinRow(ctx, 'gap', 'Space around windows', {subtitle: 'In pixels'}));
    const keys = group(result, 'Keys', 'For the window you are using.');
    for (const [key, title] of [
        ['snap-top-left', 'Top left quarter'], ['snap-top-right', 'Top right quarter'],
        ['snap-bottom-left', 'Bottom left quarter'], ['snap-bottom-right', 'Bottom right quarter'],
        ['snap-next', 'Next zone'], ['snap-previous', 'Previous zone'],
    ])
        keys.add(shortcutRow(ctx, key, title));
    return subpage('Window snapping', result);
}

export function monitorPage(ctx) {
    const result = page('System monitor', 'utilities-system-monitor-symbolic', 'system-monitor');
    const shown = group(result, 'On the bar', 'Click the numbers for graphs.');
    shown.add(switchRow(ctx, 'show-processor', 'Processor', 'How busy it is'));
    shown.add(switchRow(ctx, 'show-memory', 'Memory', 'How full it is'));
    shown.add(switchRow(ctx, 'show-temperature', 'Temperature', 'Of the processor, if your computer has a sensor for it'));
    shown.add(switchRow(ctx, 'show-network', 'Network', 'What comes in and goes out'));
    const how = group(result, 'Numbers');
    how.add(spinRow(ctx, 'interval', 'Update every', {subtitle: 'In seconds'}));
    how.add(switchRow(ctx, 'fahrenheit', 'Degrees Fahrenheit'));
    return subpage('System monitor', result);
}
