// Preferences page "Pinned": pinned apps and folders, plus the places and application shortcuts of the menu (all
// reorderable). The power buttons live on the Menu page. In the Grid layout the places become buttons at the bottom
// and the application / extra shortcuts do not exist, so those groups are hidden (their values are kept).
//
// Public API:
//   createPinnedPage(ctx: PrefsContext): Adw.PreferencesPage
//   PrefsContext (prefs/context.ts): {settings, extensionDir, window, metadata}

import Adw from 'gi://Adw';

import type {PrefsContext} from '../context.js';
import {createEntryList} from '../lists.js';
import {group, switchRow, watch} from '../widgets.js';

const CLASSIC_PLACES = 'Places listed in the right pane.';
const GRID_PLACES = 'Places shown as buttons at the bottom of the menu.';

export function createPinnedPage(ctx: PrefsContext): Adw.PreferencesPage {
    const page = new Adw.PreferencesPage({
        name: 'pinned',
        title: 'Pinned',
        icon_name: 'starred-symbolic',
    });
    const s = ctx.settings;

    const pinned = createEntryList(ctx, {
        title: 'Pinned apps',
        description: 'Shown in the pinned view. Folders can hold several apps.',
        kind: 'pinned',
        source: {get: () => s.get('pinned-apps'), set: v => s.set('pinned-apps', v), keys: ['pinned-apps']},
        reset: true,
    });
    page.add(pinned);

    const directories = createEntryList(ctx, {
        title: 'Folder shortcuts',
        description: CLASSIC_PLACES,
        kind: 'directory',
        source: {get: () => s.get('directory-shortcuts'), set: v => s.set('directory-shortcuts', v), keys: ['directory-shortcuts']},
        reset: true,
    });
    page.add(directories);

    const applications = createEntryList(ctx, {
        title: 'Application shortcuts',
        description: 'Apps, commands and separators listed in the right pane.',
        kind: 'application',
        source: {get: () => s.get('application-shortcuts'), set: v => s.set('application-shortcuts', v), keys: ['application-shortcuts']},
        reset: true,
    });
    page.add(applications);

    const extra = group(ctx, 'Extra shortcuts', [
        switchRow(ctx, 'show-external-devices', 'External devices', 'Mounted drives and network locations, with an eject button'),
        switchRow(ctx, 'show-bookmarks', 'Bookmarks', 'The bookmarks of the Files sidebar'),
    ], {reset: ['show-external-devices', 'show-bookmarks'], description: 'Listed between the folder shortcuts and the application shortcuts.'});
    page.add(extra);

    const sync = (): void => {
        const grid = ctx.settings.get('layout-style') === 'Grid';
        directories.set_description(grid ? GRID_PLACES : CLASSIC_PLACES);
        applications.set_visible(!grid);
        extra.set_visible(!grid);
    };
    sync();
    watch(ctx, page, ['layout-style'], sync);

    return page;
}
