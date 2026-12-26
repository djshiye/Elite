// SPDX-License-Identifier: GPL-2.0-or-later
// The "Clicks & keys" page: clicks, scrolling, number keys and the bar's menus.
import Adw from 'gi://Adw';

import {commandList} from './commandList.js';
import {parseMenuEntries} from '../shared/model.js';
import {shortcutRow} from './shortcutRow.js';
import {
    comboRow, expanderRow, group, page, sensitiveWhen, spinRow, switchRow,
} from './rows.js';

const CLICKS = [
    ['CYCLE-MIN', 'Switch, then minimize'],
    ['CYCLE', 'Switch between windows'],
    ['RAISE', 'Bring to the front'],
    ['MINIMIZE', 'Show or minimize'],
    ['TOGGLE-SHOWPREVIEW', 'Previews or minimize'],
    ['TOGGLE-CYCLE', 'Switch or minimize'],
    ['TOGGLE-SPREAD', 'Spread or minimize'],
    ['LAUNCH', 'Open a new window'],
    ['QUIT', 'Close the app'],
];

const SCROLLS = [
    ['CYCLE_WINDOWS', 'Switch windows'],
    ['SWITCH_WORKSPACE', 'Switch workspace'],
    ['CHANGE_VOLUME', 'Change the volume'],
    ['PASS_THROUGH', 'Leave it to GNOME'],
    ['NOTHING', 'Do nothing'],
];

const TITLES = 'show-apps-button-context-menu-titles';
const COMMANDS = 'show-apps-button-context-menu-commands';

export function clicksPage(ctx) {
    const {settings} = ctx;
    const result = page('Clicks & keys', 'input-mouse-symbolic', 'clicks');

    const clicks = group(result, 'Clicking an app');
    clicks.add(comboRow(ctx, 'click-action', 'Click', CLICKS, 'What clicking a running app does'));
    const others = expanderRow('Other clicks', 'Shift and the middle button');
    others.add_row(comboRow(ctx, 'shift-click-action', 'Shift and click', CLICKS));
    others.add_row(comboRow(ctx, 'middle-click-action', 'Middle click', CLICKS));
    others.add_row(comboRow(ctx, 'shift-middle-click-action', 'Shift and middle click', CLICKS));
    clicks.add(others);

    const scrolling = group(result, 'Scrolling');
    scrolling.add(comboRow(ctx, 'scroll-icon-action', 'Scrolling on an app', SCROLLS));
    scrolling.add(comboRow(ctx, 'scroll-panel-action', 'Scrolling on the bar', SCROLLS));
    const fine = expanderRow('Scrolling details');
    fine.add_row(spinRow(ctx, 'scroll-icon-delay', 'Pause between steps on an app',
        {subtitle: 'In milliseconds', step: 50}));
    fine.add_row(spinRow(ctx, 'scroll-panel-delay', 'Pause between steps on the bar',
        {subtitle: 'In milliseconds', step: 50}));
    fine.add_row(switchRow(ctx, 'scroll-panel-show-ws-popup', 'Show the workspace pop-up'));
    scrolling.add(fine);

    const numbers = group(result, 'Number keys');
    numbers.add(switchRow(ctx, 'hot-keys', 'Open apps with number keys',
        'Super and 1 opens the first app on the bar, Super and 2 the second'));
    const keys = expanderRow('Number key options');
    keys.add_row(comboRow(ctx, 'hotkey-prefix-text', 'Keys to hold', [['Super', 'Super'], ['SuperAlt', 'Super + Alt']]));
    keys.add_row(comboRow(ctx, 'shortcut-num-keys', 'Which number keys',
        [['BOTH', 'Both'], ['NUM_ROW', 'Top row'], ['NUM_KEYPAD', 'Number pad']]));
    keys.add_row(switchRow(ctx, 'shortcut-previews', 'Show previews if an app has several windows'));
    keys.add_row(comboRow(ctx, 'hotkeys-overlay-combo', 'Show the numbers on the icons',
        [['TEMPORARILY', 'For a moment'], ['ALWAYS', 'Always'], ['NEVER', 'Never']]));
    keys.add_row(sensitiveWhen(ctx,
        spinRow(ctx, 'overlay-timeout', 'How long after a number key', {subtitle: 'In milliseconds', step: 50}),
        ['hotkeys-overlay-combo'], s => s.get_string('hotkeys-overlay-combo') === 'TEMPORARILY'));
    keys.add_row(shortcutRow(ctx, 'shortcut', 'Shortcut to show the numbers'));
    keys.add_row(spinRow(ctx, 'shortcut-timeout', 'How long after that shortcut',
        {subtitle: 'In milliseconds', step: 100}));
    keys.add_row(switchRow(ctx, 'shortcut-overlay-on-secondary', 'Show the numbers on every screen'));
    numbers.add(sensitiveWhen(ctx, keys, ['hot-keys'], s => s.get_boolean('hot-keys')));

    const menus = group(result, 'App menus', 'What you get when you right-click an app.');
    menus.add(switchRow(ctx, 'secondarymenu-contains-appmenu', 'Include the app’s own menu items'));
    menus.add(switchRow(ctx, 'secondarymenu-contains-showdetails', 'Include “App Details”'));

    const own = new Adw.PreferencesGroup({
        title: 'Your items in the bar’s menu', description: 'Right-click an empty part of the bar to see them.',
    });
    result.add(own);
    const entries = () => parseMenuEntries(settings.get_string('context-menu-entries'));
    own.set_header_suffix(commandList(ctx, {
        keys: ['context-menu-entries'],
        title: 'Your items in the bar’s menu',
        add: row => own.add(row),
        remove: row => own.remove(row),
        read: entries,
        write: list => settings.set_string('context-menu-entries', JSON.stringify(list)),
        reset: () => settings.reset('context-menu-entries'),
        byDefault: () => parseMenuEntries(settings.get_default_value('context-menu-entries').unpack()),
    }));

    // Stored as two lists side by side: the names and the commands.
    const apps = new Adw.PreferencesGroup({
        title: 'Your items in the Show apps button’s menu', description: 'Right-click the button to see them.',
    });
    result.add(apps);
    apps.set_header_suffix(commandList(ctx, {
        keys: [TITLES, COMMANDS],
        title: 'Your items in the Show apps button’s menu',
        add: row => apps.add(row),
        remove: row => apps.remove(row),
        read: () => {
            const commands = settings.get_strv(COMMANDS);
            return settings.get_strv(TITLES).map((title, i) => ({title, cmd: commands[i] ?? ''}));
        },
        write: list => {
            settings.set_strv(COMMANDS, list.map(e => e.cmd));
            settings.set_strv(TITLES, list.map(e => e.title));
        },
        reset: () => {
            settings.reset(COMMANDS);
            settings.reset(TITLES);
        },
        byDefault: () => [],
    }));
    return result;
}
