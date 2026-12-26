// SPDX-License-Identifier: GPL-2.0-or-later
// The "Desktop" page: window memory, the extension menu and the desktop tweaks.
import GLib from 'gi://GLib';

import {extensionsPage} from './extensionsPage.js';
import {iconsPage} from './iconsPage.js';
import {awakePage, monitorPage, snapPage} from './partPages.js';
import {partSettings, partSwitch} from './partSettings.js';
import {comboRow, expanderRow, group, page, sensitiveWhen, spinRow, subpageRow, switchRow, visibleWhen} from './rows.js';
import {PARTS, waitingGroup} from './waiting.js';
import {windowsPage} from './windowsPage.js';

const part = id => PARTS.find(p => p.id === id);
const isPartOn = id => s => !s.get_strv('parts-off').includes(id);

const SWITCHER_SIZES = [32, 64, 128, 256, 512];
const DASH_SIZES = [16, 22, 24, 32, 40, 48, 56, 64];
const pixels = (list, usual) => [[0, usual], ...list.map(n => [n, `${n} pixels`])];

const SPEEDS = [
    [0, 'Off'], [2, 'Nearly instant'], [3, 'Four times as fast'], [4, 'Twice as fast'], [5, 'A bit faster'],
    [1, 'GNOME’s own'], [6, 'A bit slower'], [7, 'Half as fast'], [8, 'A third as fast'],
];
const CORNERS = [
    [0, 'GNOME’s own'], [1, 'Top left'], [2, 'Top centre'], [3, 'Top right'], [7, 'Middle left'], [8, 'Middle'],
    [9, 'Middle right'], [4, 'Bottom left'], [5, 'Bottom centre'], [6, 'Bottom right'],
];
const BANNERS = [
    [0, 'Top left'], [1, 'Top centre'], [2, 'Top right'], [3, 'Bottom left'], [4, 'Bottom centre'], [5, 'Bottom right'],
];
const SHARES = [[0, 'GNOME’s own'], ...[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => [n, `${n}0 % of the screen`])];

/** The rows of the tweaks, as [title, subtitle, rows]. `ctx` has the tweaks' settings. */
function areas(ctx) {
    const onOff = (key, title, subtitle) => switchRow(ctx, key, title, subtitle);
    const choice = (key, title, choices, subtitle) => comboRow(ctx, key, title, choices, subtitle);
    const number = (key, title, options = {}) => spinRow(ctx, key, title, {subtitle: 'In pixels', themeValue: 0, ...options});
    // Stored one higher than what it means, with 0 for the theme's own.
    const space = (key, title, options = {}) => number(key, title, {offset: 1, themeValue: -1, ...options});
    const when = (key, row) => sensitiveWhen(ctx, row, [key], s => s.get_boolean(key));

    const topBar = ['GNOME’s top bar', 'Its place, its size and what is on it', [
        onOff('panel', 'Show it on the desktop'),
        onOff('panel-in-overview', 'Show it in the overview'),
        choice('top-panel-position', 'Place', [[0, 'Top'], [1, 'Bottom']]),
        number('panel-size', 'Height'),
        number('panel-icon-size', 'Icon size'),
        space('panel-button-padding-size', 'Space beside buttons'),
        space('panel-indicator-padding-size', 'Space beside icons'),
        onOff('activities-button', 'Show the Activities button'),
        onOff('clock-menu', 'Show the clock'),
        choice('clock-menu-position', 'Place of the clock', [[2, 'Left'], [0, 'Centre'], [1, 'Right']]),
        spinRow(ctx, 'clock-menu-position-offset', 'Things before the clock', {subtitle: 'How many go first on that side'}),
        onOff('quick-settings', 'Show the system menu'),
        choice('startup-status', 'After you log in, show', [[0, 'The desktop'], [1, 'The overview']]),
    ]];
    const dock = ['GNOME’s dock', 'The row of apps in the overview', [
        onOff('dash', 'Show it'),
        choice('dash-icon-size', 'Icon size', pixels(DASH_SIZES, 'As they fit')),
        onOff('dash-separator', 'Line between pinned and running apps'),
        onOff('dash-app-running', 'Dot under running apps'),
        onOff('show-apps-button', 'Show apps button'),
    ]];
    return {topBar, dock, others: [
        ['Status icons', 'Beside the clock and the system menu', [
            onOff('keyboard-layout', 'Keyboard layout'),
            onOff('accessibility-menu', 'Accessibility menu'),
            onOff('power-icon', 'Battery and power'),
            onOff('panel-notification-icon', 'Dot for new notifications'),
        ]],
        ['Clock menu', 'What opens from the clock', [
            onOff('calendar', 'Calendar'),
            onOff('events-button', 'Events'),
            onOff('world-clock', 'World clocks'),
            onOff('weather', 'Weather'),
            onOff('invert-calendar-column-items', 'Turn the order around', 'Clocks and events above, the date below'),
        ]],
        ['System menu', 'The buttons for quick settings', [
            onOff('quick-settings-dark-mode', 'Dark Style'),
            onOff('quick-settings-night-light', 'Night Light'),
            onOff('quick-settings-do-not-disturb', 'Do Not Disturb'),
            onOff('quick-settings-backlight', 'Keyboard backlight'),
            onOff('quick-settings-airplane-mode', 'Airplane Mode'),
        ]],
        ['Overview and search', 'The screen with all your windows', [
            onOff('search', 'Search box'),
            onOff('type-to-search', 'Search as soon as you type'),
            number('max-displayed-search-results', 'Results per app', {subtitle: 'In lists', themeName: 'Usual'}),
            onOff('window-picker-icon', 'App icon on each window'),
            onOff('window-preview-caption', 'Title under the window you point at'),
            onOff('window-preview-close-button', 'Close button on the window you point at'),
            number('controls-manager-spacing-size', 'Space between the parts', {themeName: 'Usual', step: 5}),
        ]],
        ['Workspaces', 'Small pictures of them, and moving between them', [
            onOff('workspace', 'Small pictures at the top of the overview'),
            when('workspace', onOff('workspace-switcher-should-show', 'Also when there is only one')),
            when('workspace', number('workspace-switcher-size', 'Their size', {subtitle: 'In percent of the screen', themeName: 'Usual'})),
            onOff('workspace-thumbnail-to-main-view', 'A click on one leaves the app grid'),
            onOff('workspaces-in-app-grid', 'Show them above the app grid'),
            onOff('workspace-peek', 'Show the edges of the next ones'),
            space('workspace-background-corner-size', 'Rounded corners', {themeName: 'Usual'}),
            onOff('workspace-wrap-around', 'Go round', 'After the last one comes the first'),
            onOff('workspace-popup', 'Show where you are when you switch with the keyboard'),
        ]],
        ['Windows', 'New windows and their menus', [
            onOff('window-maximized-on-create', 'Open new windows maximised'),
            onOff('window-demands-attention-focus', 'Go straight to a window that is ready', 'Instead of a message about it'),
            onOff('window-menu', 'Menu when you right-click a title bar'),
            when('window-menu', onOff('window-menu-take-screenshot-button', '“Take Screenshot” in that menu')),
        ]],
        ['Alt+Tab', 'Switching between apps and windows', [
            switchRow(ctx, 'switcher-popup-delay', 'Wait a moment before it shows', 'So it doesn’t flash when you are quick'),
            choice('alt-tab-icon-size', 'App icons', pixels(SWITCHER_SIZES, 'As they fit')),
            choice('alt-tab-window-preview-size', 'Window pictures', pixels(SWITCHER_SIZES, 'GNOME’s own')),
            choice('alt-tab-small-icon-size', 'Small icon on them', pixels(SWITCHER_SIZES.slice(0, 3), 'GNOME’s own')),
        ]],
        ['Messages and volume', 'What pops up over your windows', [
            choice('notification-banner-position', 'Notifications', BANNERS),
            onOff('osd', 'Volume and brightness'),
            when('osd', choice('osd-position', 'Place of volume and brightness', CORNERS)),
        ]],
        ['Keys and pointer', 'The Super key, right clicks and the hot corner', [
            onOff('overlay-key', 'Super opens the overview'),
            when('overlay-key', onOff('double-super-to-appgrid', 'Super twice opens the app grid')),
            onOff('background-menu', 'Menu when you right-click the desktop'),
            onOff('ripple-box', 'Rings at the hot corner'),
        ]],
        ['Look and movement', 'Animations, colours and corners', [
            choice('animation', 'Animations', SPEEDS),
            onOff('accent-color-icon', 'Icons in your accent colour'),
            onOff('theme', 'Softer corners', 'On Alt+Tab, volume and the snap preview'),
        ]],
        ['Looking Glass', 'GNOME’s tool for developers', [
            choice('looking-glass-width', 'Width', SHARES),
            choice('looking-glass-height', 'Height', SHARES),
        ]],
    ]};
}

export function desktopPage(ctx) {
    const result = page('Desktop', 'user-desktop-symbolic', 'desktop');
    result.add(waitingGroup(ctx, PARTS.map(p => p.id).filter(id => id !== 'bar')));
    /** A part's switch, and a row that opens its settings. */
    const addPart = (box, id, title, subtitle, makePage) => {
        const settings = partSettings(ctx, id);
        box.add(partSwitch(ctx, part(id)));
        box.add(sensitiveWhen(ctx, subpageRow(ctx, title, subtitle, () => makePage(ctx.withSettings(settings))),
            ['parts-off'], isPartOn(id)));
    };

    const memory = partSettings(ctx, 'window-memory');
    const windows = group(result, 'Windows');
    windows.add(partSwitch(ctx, part('window-memory')));
    let details = null;
    const makeDetails = () => (details ??= windowsPage(ctx.withSettings(memory)));
    windows.add(sensitiveWhen(ctx, subpageRow(ctx, 'What comes back', 'And for which apps and windows', makeDetails),
        ['parts-off'], isPartOn('window-memory')));
    addPart(windows, 'window-snap', 'How windows snap', 'Corners, zones and keys', snapPage);
    // "More settings" in a window's menu asks for one app or rule.
    ctx.withSettings(memory).watch(['request'], () => {
        const [, name] = memory.get_string('request').match(/^show:(.*)$/s) ?? [];
        if (name === undefined)
            return;
        memory.reset('request');
        GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            ctx.window.visible_page_name = 'desktop';
            if (!details?.get_mapped())
                ctx.window.push_subpage(makeDetails());
            details.showRule(name);
            return GLib.SOURCE_REMOVE;
        });
    });

    addPart(group(result, 'Files'), 'desktop-icons', 'How the icons look', 'Size, order, Home and Trash', iconsPage);
    const computer = group(result, 'Computer');
    addPart(computer, 'keep-awake', 'When it stays awake', 'The screen, full-screen apps and keys', awakePage);
    addPart(computer, 'system-monitor', 'What it shows', 'Processor, memory, temperature and network', monitorPage);
    addPart(group(result, 'Extensions'), 'extension-menu', 'What is in the menu', 'Its buttons, and which extensions it lists',
        extensionsPage);

    const tweaks = group(result, 'GNOME');
    tweaks.add(partSwitch(ctx, part('desktop-tweaks')));
    const {topBar, dock, others} = areas(ctx.withSettings(partSettings(ctx, 'desktop-tweaks')));
    const add = ([title, subtitle, rows]) => {
        const area = expanderRow(title, subtitle);
        rows.forEach(row => area.add_row(row));
        tweaks.add(sensitiveWhen(ctx, area, ['parts-off'], isPartOn('desktop-tweaks')));
        return area;
    };
    // With Everbar's bar on, that bar's own pages have these.
    visibleWhen(ctx, add(topBar), ['parts-off', 'parts-waiting'], s =>
        !isPartOn('bar')(s) || s.get_strv('parts-waiting').some(w => w.startsWith('bar=')));
    visibleWhen(ctx, add(dock), ['parts-off', 'stockgs-keep-dash'], s => !isPartOn('bar')(s) || s.get_boolean('stockgs-keep-dash'));
    others.forEach(add);
    return result;
}
