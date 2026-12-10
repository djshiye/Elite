// The panel button settings, shown on the General page: what the button shows and where it sits (main page),
// plus its size, padding, click actions and context menu (the "More button options" sub-page).
//
// Public API:
//   panelButtonGroup(ctx: PrefsContext): Adw.PreferencesGroup     the "Panel button" group of the General page
//   PrefsContext (prefs/context.ts): {settings, extensionDir, window, metadata}

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk?version=4.0';

import {menuUnreachable} from '../../core/menuReach.js';
import {BUTTON_ICON_SIZE, BUTTON_PADDING} from '../../core/limits.js';
import type {SettingKey} from '../../core/settings.js';
import type {PrefsContext} from '../context.js';
import {createIconRow} from '../iconPicker.js';
import {createEntryList} from '../lists.js';
import {enumRow, entryRow, group, label, type Option, spinRow, subpageRow, type SubpageSpec, switchRow, watch, addSearchProxies} from '../widgets.js';

const CLICK: readonly Option[] = [['Menu', 'Open the menu'], ['ContextMenu', 'Open the context menu'], ['None', 'Do nothing']];

/** `menu-position-alignment`: a 0..100 slider (Left - Centre - Right), shown only while the button is centred in the panel. */
function alignmentRow(ctx: PrefsContext): Adw.ActionRow {
    const scale = new Gtk.Scale({
        orientation: Gtk.Orientation.HORIZONTAL,
        adjustment: new Gtk.Adjustment({lower: 0, upper: 100, step_increment: 1, page_increment: 10, value: ctx.settings.get('menu-position-alignment')}),
        digits: 0,
        draw_value: false,
        hexpand: true,
        valign: Gtk.Align.CENTER,
        width_request: 220,
    });
    scale.add_mark(0, Gtk.PositionType.BOTTOM, 'Left');
    scale.add_mark(50, Gtk.PositionType.BOTTOM, 'Centre');
    scale.add_mark(100, Gtk.PositionType.BOTTOM, 'Right');
    label(scale, 'Menu alignment');
    ctx.settings.raw.bind('menu-position-alignment', scale.adjustment, 'value', Gio.SettingsBindFlags.DEFAULT);
    const row = new Adw.ActionRow({
        title: 'Menu alignment',
        subtitle: 'Where the menu opens under a centred button',
        activatable_widget: scale,
    });
    row.add_suffix(scale);
    const refresh = (): void => {
        row.visible = ctx.settings.get('position-in-panel') === 'Center';
    };
    refresh();
    watch(ctx, row, ['position-in-panel'], refresh);
    return row;
}

/** The sub-page with the button settings most people never change. */
function moreButtonGroups(ctx: PrefsContext): Adw.PreferencesGroup[] {
    const iconSize = spinRow(ctx, 'menu-button-icon-size', 'Icon size', BUTTON_ICON_SIZE.min, BUTTON_ICON_SIZE.max, {subtitle: 'In pixels'});
    const refresh = (): void => {
        const mode = ctx.settings.get('menu-button-appearance');
        iconSize.set_visible(mode === 'Icon' || mode === 'Icon_Text' || mode === 'Text_Icon');
    };
    refresh();
    watch(ctx, iconSize, ['menu-button-appearance'], refresh);

    const sizeKeys: SettingKey[] = ['menu-button-icon-size', 'menu-button-padding', 'menu-button-position-offset'];
    const clickKeys: SettingKey[] = ['menu-button-left-click-action', 'menu-button-middle-click-action', 'menu-button-right-click-action'];
    return [
        group(ctx, 'Size and spacing', [
            iconSize,
            spinRow(ctx, 'menu-button-padding', 'Horizontal padding', BUTTON_PADDING.min, BUTTON_PADDING.max, {subtitle: 'In pixels', special: [{value: -1, label: 'Default'}]}),
            spinRow(ctx, 'menu-button-position-offset', 'Position offset', 0, 20, {
                subtitle: 'Number of panel items to skip from the chosen edge',
            }),
        ], {reset: sizeKeys}),
        group(ctx, 'Clicks', [
            enumRow(ctx, 'menu-button-left-click-action', 'Left click', CLICK),
            enumRow(ctx, 'menu-button-middle-click-action', 'Middle click', CLICK),
            enumRow(ctx, 'menu-button-right-click-action', 'Right click', CLICK),
        ], {reset: clickKeys}),
        createEntryList(ctx, {
            title: 'Context menu',
            description: 'Shown by a click set to “Open the context menu” (right click by default), or with the Menu key on the focused button.',
            kind: 'context',
            source: {get: () => ctx.settings.get('context-menu-items'), set: v => ctx.settings.set('context-menu-items', v), keys: ['context-menu-items']},
            reset: true,
        }),
    ];
}

export function panelButtonGroup(ctx: PrefsContext): Adw.PreferencesGroup {
    const appearance = enumRow(ctx, 'menu-button-appearance', 'Show', [
        ['Icon', 'Icon only'],
        ['Text', 'Text only'],
        ['Icon_Text', 'Icon, then text'],
        ['Text_Icon', 'Text, then icon'],
        ['None', 'Nothing (hidden button)'],
    ]);
    const iconRow = createIconRow(ctx);
    const text = entryRow(ctx, 'menu-button-text', 'Label');

    // Only the rows that apply to what the button shows are on screen.
    const refresh = (): void => {
        const mode = ctx.settings.get('menu-button-appearance');
        iconRow.set_visible(mode === 'Icon' || mode === 'Icon_Text' || mode === 'Text_Icon');
        text.set_visible(mode === 'Text' || mode === 'Icon_Text' || mode === 'Text_Icon');
    };
    refresh();
    watch(ctx, appearance, ['menu-button-appearance'], refresh);

    const moreSpec: SubpageSpec = {
        title: 'More button options',
        subtitle: 'Size, padding, clicks and the right-click menu',
        keywords: ['Context menu', 'Right-click menu', 'Middle click', 'Right click', 'Click actions', 'Offset', 'Button size'],
        build: () => moreButtonGroups(ctx),
    };
    const more = subpageRow(ctx, moreSpec);

    // Hiding the button while nothing else opens the menu would lock the user out: say so, with the fix at hand.
    const unreachable = new Adw.ActionRow({
        title: 'The menu cannot be opened',
        subtitle: 'The button is hidden and no key opens the menu',
    });
    unreachable.add_prefix(new Gtk.Image({icon_name: 'dialog-warning-symbolic', css_classes: ['warning']}));
    const fix = new Gtk.Button({label: 'Turn On Super Key', valign: Gtk.Align.CENTER, css_classes: ['suggested-action']});
    fix.connect('clicked', () => ctx.settings.set('super-key-toggle', true));
    unreachable.add_suffix(fix);
    const syncUnreachable = (): void => unreachable.set_visible(menuUnreachable(
        ctx.settings.get('menu-button-appearance'), ctx.settings.get('super-key-toggle'), ctx.settings.get('spawn-hotkey')));
    syncUnreachable();
    watch(ctx, unreachable, ['menu-button-appearance', 'super-key-toggle', 'spawn-hotkey'], syncUnreachable);

    const panelGroup = group(ctx, 'Panel button', [
        unreachable,
        appearance,
        iconRow,
        text,
        enumRow(ctx, 'position-in-panel', 'Position', [['Left', 'Left'], ['Center', 'Centre'], ['Right', 'Right']]),
        alignmentRow(ctx),
        switchRow(ctx, 'multi-monitor', 'Show on every monitor', 'Add the button to the panel of each monitor (Dash to Panel)'),
        switchRow(ctx, 'hide-activities-button', 'Hide the Activities button', 'Restored to its previous state when Spawn is turned off'),
        more,
    ], {
        reset: [
            'menu-button-appearance', 'menu-button-text', 'menu-button-icon', 'position-in-panel',
            'menu-position-alignment', 'multi-monitor', 'hide-activities-button',
        ],
    });
    addSearchProxies(panelGroup, [[more, moreSpec]]);
    return panelGroup;
}
