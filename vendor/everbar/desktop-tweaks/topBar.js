// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME's own top bar, for a desktop without Everbar's bar, and what is in its menus.
import Gio from 'gi://Gio';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const {layoutManager, panel} = Main;
const area = name => panel.statusArea[name];

/** Settings that show or hide one thing: [key, its actor]. */
const shown = list => list.map(([key, find]) => ({keys: [key], apply: tweak => tweak.isOn(key) || tweak.hide(find())}));

/** Settings that show or hide one button of the bar. */
const buttons = (list, more = {}) => list.map(([key, name]) => ({
    keys: [key], ...more, apply: tweak => tweak.isOn(key) || tweak.hide(area(name)?.container),
}));

// The style classes for all sizes. tools/build.sh writes them.
const sizes = Gio.File.new_for_uri(import.meta.url).get_parent().get_child('sizes.css');
let sizesUsed = 0;

function useSizes(on) {
    const theme = St.ThemeContext.get_for_stage(global.stage).get_theme();
    sizesUsed += on ? 1 : -1;
    if (on && sizesUsed === 1)
        theme.load_stylesheet(sizes);
    else if (!on && !sizesUsed)
        theme.unload_stylesheet(sizes);
}

/** A setting where 0 means the theme's, and any other number picks a style class. */
const sized = key => ({
    keys: [key], barHasIt: true, apply(tweak) {
        const size = tweak.number(key);
        if (size <= 0)
            return;
        useSizes(true);
        tweak.add(() => useSizes(false));
        tweak.look(`everbar-${key}-${size}`);
    },
});

function hidePanel(tweak) {
    const {panelBox} = layoutManager;
    const onDesktop = tweak.isOn('panel');
    const inOverview = tweak.isOn('panel-in-overview');
    if (!onDesktop) {
        // Windows get the space, also while the overview shows the bar, or they would all change size there.
        tweak.set(layoutManager._trackedActors.find(t => t.actor === panelBox), 'affectsStruts', false);
        layoutManager._queueUpdateRegions();
        tweak.add(() => layoutManager._queueUpdateRegions());
    }
    if (onDesktop && inOverview)
        return;
    let isOverview = Main.overview.visible;
    const sync = tweak.hide(panelBox, () => !(isOverview ? inOverview : onDesktop));
    const follow = value => () => {
        isOverview = value;
        sync();
    };
    tweak.connect(Main.overview, 'showing', follow(true), 'hiding', follow(false));
}

function moveToBottom(tweak) {
    if (tweak.number('top-panel-position') === 0)
        return;
    const {panelBox} = layoutManager;
    const place = () => {
        const {primaryMonitor: screen} = layoutManager;
        if (screen)
            panelBox.set_position(screen.x, screen.y + screen.height - panelBox.height);
    };
    tweak.add(() => layoutManager._updateBoxes());
    tweak.replace(layoutManager, '_updateBoxes', original => function (...args) {
        original.apply(this, args);
        place();
    });
    tweak.connect(panelBox, 'notify::height', place);
    place();
}

function moveClock(tweak) {
    const {container} = area('dateMenu') ?? {};
    const parent = container?.get_parent();
    const place = tweak.number('clock-menu-position');
    const offset = tweak.number('clock-menu-position-offset');
    if (!parent || !place && !offset)
        return;
    const put = (box, index) => {
        container.get_parent()?.remove_child(container);
        box.insert_child_at_index(container, Math.min(index, box.get_n_children()));
    };
    const index = parent.get_children().indexOf(container);
    tweak.add(() => put(parent, index));
    put([panel._centerBox, panel._rightBox, panel._leftBox][place], offset);
}

function turnCalendarAround(tweak) {
    const column = area('dateMenu')?._calendar.get_parent();
    if (!column || !tweak.isOn('invert-calendar-column-items'))
        return;
    const order = list => list.forEach((child, index) => column.set_child_at_index(child, index));
    const before = column.get_children();
    order([...before].reverse());
    tweak.add(() => order(before.filter(child => child.get_parent() === column)));
}

// GNOME fills its quick settings in the background while it starts.
function inQuickSettings(tweak, fn) {
    const quick = area('quickSettings');
    if (quick?._system)
        fn(quick);
    else if (quick)
        tweak.connect(quick._indicators, 'child-added', () => {
            tweak.release(quick._indicators);
            fn(quick);
        });
}

const QUICK = {
    'quick-settings-dark-mode': '_darkMode',
    'quick-settings-night-light': '_nightLight',
    'quick-settings-do-not-disturb': '_doNotDisturb',
    'quick-settings-backlight': '_backlight',
    'quick-settings-airplane-mode': '_rfkill',
};

// barHasIt: only without Everbar's bar, which has settings of its own for these.
export const topBar = [
    {keys: ['panel', 'panel-in-overview'], barHasIt: true, apply: hidePanel},
    {keys: ['top-panel-position'], barHasIt: true, apply: moveToBottom},
    {
        keys: ['panel-size'], barHasIt: true,
        apply: tweak => tweak.number('panel-size') > 0 && tweak.set(panel, 'style', `height: ${tweak.number('panel-size')}px;`),
    },
    ...['panel-icon-size', 'panel-button-padding-size', 'panel-indicator-padding-size'].map(sized),
    ...buttons([['activities-button', 'activities'], ['clock-menu', 'dateMenu'], ['quick-settings', 'quickSettings']],
        {barHasIt: true}),
    {keys: ['clock-menu-position', 'clock-menu-position-offset'], barHasIt: true, apply: moveClock},

    ...buttons([['keyboard-layout', 'keyboard'], ['accessibility-menu', 'a11y']]),
    ...shown([
        ['panel-notification-icon', () => area('dateMenu')?._indicator],
        ['world-clock', () => area('dateMenu')?._clocksItem],
        ['weather', () => area('dateMenu')?._weatherItem],
        ['calendar', () => area('dateMenu')?._calendar],
        ['events-button', () => area('dateMenu')?._eventsItem],
    ]),
    {keys: ['invert-calendar-column-items'], apply: turnCalendarAround},
    {
        keys: ['power-icon'],
        apply: tweak => tweak.isOn('power-icon') || inQuickSettings(tweak, quick => tweak.hide(quick._system)),
    },
    ...Object.entries(QUICK).map(([key, name]) => ({
        keys: [key],
        apply: tweak => tweak.isOn(key) || inQuickSettings(tweak, quick =>
            quick[name]?.quickSettingsItems.forEach(item => tweak.hide(item))),
    })),
];
