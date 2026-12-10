// Preferences page "About": version, licence, backup / restore and the ArcMenu import (a sub-page), links and credits (incl. ArcMenu).
// createShortcutsGroup (the keys of the open menu) is shown by the General page's "Keys in the menu" sub-page.
//
// Public API:
//   createAboutPage(ctx: PrefsContext): Adw.PreferencesPage
//   PrefsContext (prefs/context.ts): {settings, extensionDir, window, metadata}

import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk?version=4.0';

import type {PrefsContext} from '../context.js';
import {backupGroup} from '../backupRows.js';
import {changelogUrl} from '../../core/updateNotice.js';
import {keycap, shortcutKeys} from '../shortcutDialog.js';
import {addSearchProxies, group, subpageRow, type SubpageSpec, watch} from '../widgets.js';
import {createImportPage} from './import.js';

function linkRow(ctx: PrefsContext, title: string, url: string, subtitle?: string): Adw.ActionRow {
    const row = new Adw.ActionRow({title, activatable: true});
    row.set_subtitle(subtitle ?? url);
    row.add_suffix(new Gtk.Image({icon_name: 'adw-external-link-symbolic'}));
    row.connect('activated', () => {
        new Gtk.UriLauncher({uri: url}).launch(ctx.window, null, null);
    });
    return row;
}

function infoRow(title: string, value: string): Adw.ActionRow {
    const row = new Adw.ActionRow({title});
    const label = new Gtk.Label({label: value, css_classes: ['dim-label'], selectable: true, valign: Gtk.Align.CENTER});
    row.add_suffix(label);
    return row;
}

type Shortcut = readonly [title: string, accelerator: string, subtitle?: string];

/** Row with the title on the left and keycap-style shortcut labels (Gtk.ShortcutLabel) on the right. */
function shortcutRow([title, accelerator, subtitle]: Shortcut): Adw.ActionRow {
    const row = new Adw.ActionRow({title});
    if (subtitle)
        row.set_subtitle(subtitle);
    row.add_suffix(new Gtk.ShortcutLabel({accelerator, valign: Gtk.Align.CENTER}));
    return row;
}

// Gtk.ShortcutLabel prints raw key names ("Page_Up"), so keys named in words get their own keycaps (shortcutDialog.ts).

/** Keycaps for keys named in words, "/" between alternatives. */
function wordKeys(keys: readonly string[]): Gtk.Box {
    const box = new Gtk.Box({spacing: 6, valign: Gtk.Align.CENTER});
    keys.forEach((key, i) => {
        if (i > 0)
            box.append(new Gtk.Label({label: '/', css_classes: ['dim-label']}));
        box.append(keycap(key));
    });
    return box;
}

function wordKeysRow(title: string, keys: readonly string[]): Adw.ActionRow {
    const row = new Adw.ActionRow({title});
    row.add_suffix(wordKeys(keys));
    return row;
}

/** Several key combinations side by side with "/" between them. */
function alternatives(items: readonly Gtk.Widget[]): Gtk.Box {
    const box = new Gtk.Box({spacing: 8, valign: Gtk.Align.CENTER});
    items.forEach((item, i) => {
        if (i > 0)
            box.append(new Gtk.Label({label: '/', css_classes: ['dim-label']}));
        box.append(item);
    });
    return box;
}

/** The keys the menu answers to while it is open. The first row follows the `spawn-hotkey` setting. */
export function createShortcutsGroup(ctx: PrefsContext): Adw.PreferencesGroup {
    const open = new Adw.ActionRow({title: 'Open or close the menu'});
    let openKeys: Gtk.Widget | null = null;
    const showOpen = (): void => {
        const custom = (ctx.settings.get('spawn-hotkey') as string[]).filter(k => k.trim() !== '');
        if (openKeys)
            open.remove(openKeys);
        openKeys = custom.length > 0 ?
            alternatives(custom.map(k => shortcutKeys(k))) :
            wordKeys(['Super']);
        open.add_suffix(openKeys);
        open.set_subtitle(custom.length > 0 ? 'Your own shortcut' : 'Tap the Super key');
    };
    showOpen();

    const search = new Adw.ActionRow({title: 'Search', subtitle: 'Just start typing'});
    search.add_suffix(new Gtk.Label({label: 'Any letter', css_classes: ['dim-label'], valign: Gtk.Align.CENTER}));

    const g = group(ctx, 'Keyboard shortcuts', [
        open,
        search,
        shortcutRow(['Move between items', 'Up Down Left Right']),
        shortcutRow(['Move between panes', 'Tab']),
        shortcutRow(['Open the selected item', 'Return']),
        shortcutRow(['Open and keep the menu open', '<Control>Return', 'Ctrl+click on an item does the same']),
        shortcutRow(['Open an item\u2019s menu', 'Menu <Shift>F10']),
        shortcutRow(['Reorder pinned apps', '<Control>Up <Control>Down', 'Ctrl+Left and Ctrl+Right too, in a grid']),
        shortcutRow(['Move a pinned app to the start or end', '<Control>Home <Control>End']),
        shortcutRow(['Rename a folder', 'F2']),
        shortcutRow(['Unpin an app', 'Delete']),
        shortcutRow(['Undo the last change', '<Control>z', 'Unpin, pin, hide, remove from a folder or delete a folder']),
        shortcutRow(['Jump to the first or last item', 'Home End']),
        wordKeysRow('Jump a page at a time', ['Page Up', 'Page Down']),
        shortcutRow(['Step back', 'Escape', 'Clears the search, goes back a view, then closes the menu']),
    ], {description: 'These work while the menu is open.'});
    watch(ctx, g, ['spawn-hotkey'], showOpen);
    return g;
}

export function createAboutPage(ctx: PrefsContext): Adw.PreferencesPage {
    const page = new Adw.PreferencesPage({
        name: 'about',
        title: 'About',
        icon_name: 'help-about-symbolic',
    });

    const meta = ctx.metadata;
    const name = String(meta['name'] ?? 'Spawn');
    const url = String(meta['url'] ?? 'https://github.com/djshiye/spawn').replace(/\/+$/, '');
    const version = String(meta['version-name'] ?? meta['version'] ?? '');

    const head = new Adw.PreferencesGroup();
    const title = new Gtk.Label({label: name, css_classes: ['title-1'], margin_top: 12});
    const tagline = new Gtk.Label({
        label: 'A fast, resilient application menu for GNOME Shell',
        css_classes: ['dim-label'],
        wrap: true,
        justify: Gtk.Justification.CENTER,
        margin_bottom: 6,
    });
    const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 6});
    box.append(new Gtk.Image({icon_name: 'view-app-grid-symbolic', pixel_size: 64, margin_top: 12}));
    box.append(title);
    box.append(tagline);
    head.add(box);
    page.add(head);

    page.add(group(ctx, 'Details', [
        infoRow('Version', version),
        infoRow('Licence', 'GPL-2.0-or-later'),
        infoRow('Extension UUID', String(meta['uuid'] ?? '')),
    ]));

    // Back up, restore and the ArcMenu import: everything that moves settings in or out, in one place.
    const yours = backupGroup(ctx);
    yours.set_title('Your settings');
    const importSpec: SubpageSpec = {
        title: 'Import from ArcMenu',
        subtitle: 'Bring over your ArcMenu pinned apps, folders and settings',
        keywords: ['ArcMenu', 'Migrate', 'Migration'],
        keywordsOnly: true,
        build: () => createImportPage(ctx),
    };
    const importRow = subpageRow(ctx, importSpec);
    yours.add(importRow);
    addSearchProxies(yours, [[importRow, importSpec]]);
    page.add(yours);

    page.add(group(ctx, 'Links', [
        linkRow(ctx, 'What\u2019s New', changelogUrl(url), 'What changed in each version'),
        linkRow(ctx, 'Source code', url),
        linkRow(ctx, 'Report an issue', `${url}/issues`),
    ]));

    page.add(group(ctx, 'Credits', [
        linkRow(
            ctx,
            'ArcMenu',
            'https://gitlab.com/arcmenu/ArcMenu',
            'Spawn is a derivative work of ArcMenu (GPL-2.0-or-later) and keeps its layout, settings names and icon set. Thanks to the ArcMenu authors and contributors.',
        ),
        linkRow(ctx, 'Dash to Panel', 'https://github.com/home-sweet-gnome/dash-to-panel', 'Supported as a panel host'),
    ]));
    return page;
}
