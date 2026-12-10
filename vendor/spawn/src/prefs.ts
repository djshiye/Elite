// Preferences entry point (Adw). Runs in the prefs process: no Main, no global.
//
// Public API:
//   default class SpawnPreferences extends ExtensionPreferences
//   fillPreferencesWindow(window): adds the pages in PAGES order; each page comes from
//   prefs/pages/<name>.ts (create<Name>Page(ctx) -> Adw.PreferencesPage). A page that throws
//   while it is built is replaced by an error page so the rest of the window still opens.

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {PREFS_PAGE_NAMES, type PrefsPageName} from './core/prefsPages.js';
import {SpawnSettings} from './core/settings.js';
import {parseMetadataVersion, versionOf} from './core/updateNotice.js';
import type {PrefsContext} from './prefs/context.js';
import {createAboutPage} from './prefs/pages/about.js';
import {createAppearancePage} from './prefs/pages/appearance.js';
import {createGeneralPage} from './prefs/pages/general.js';
import {createMenuPage} from './prefs/pages/menu.js';
import {createPinnedPage} from './prefs/pages/pinned.js';
import {showStatusBanner} from './prefs/statusBanner.js';
import {showUpdateNoticeIfNeeded} from './prefs/updateToast.js';

const PAGE_BUILDERS: Record<PrefsPageName, readonly [title: string, create: (ctx: PrefsContext) => Adw.PreferencesPage]> = {
    general: ['General', createGeneralPage],
    menu: ['Menu', createMenuPage],
    pinned: ['Pinned', createPinnedPage],
    appearance: ['Appearance', createAppearancePage],
    about: ['About', createAboutPage],
};

// Order and names come from core/prefsPages.ts, which the shell side also uses to open a page by name.
const PAGES: ReadonlyArray<readonly [name: string, title: string, create: (ctx: PrefsContext) => Adw.PreferencesPage]> =
    PREFS_PAGE_NAMES.map(name => [name, ...PAGE_BUILDERS[name]] as const);

function buildPage(ctx: PrefsContext, [name, title, create]: (typeof PAGES)[number]): Adw.PreferencesPage {
    try {
        return create(ctx);
    } catch (e) {
        logError(e as Error, `[spawn] preferences page '${name}' failed`);
        const page = new Adw.PreferencesPage({name, title, icon_name: 'dialog-warning-symbolic'});
        const group = new Adw.PreferencesGroup();
        group.add(new Adw.StatusPage({
            icon_name: 'dialog-warning-symbolic',
            title: 'This page could not be loaded',
            description: GLib.markup_escape_text(String((e as Error).message ?? e), -1),
        }));
        page.add(group);
        return page;
    }
}

/** The version in the installed metadata.json (null when it cannot be read). */
function installedVersion(dir: string): string | null {
    try {
        const [ok, bytes] = GLib.file_get_contents(GLib.build_filenamev([dir, 'metadata.json']));
        return ok ? parseMetadataVersion(new TextDecoder().decode(bytes)) : null;
    } catch {
        return null;
    }
}

export default class SpawnPreferences extends ExtensionPreferences {
    override async fillPreferencesWindow(window: Parameters<ExtensionPreferences['fillPreferencesWindow']>[0]): Promise<void> {
        // Zip install: <extension dir>/schemas. RPM install: the system schema directory (no schemas/ here).
        const schemaDir = this.dir.get_child('schemas');
        const schemaSource = schemaDir.query_exists(null)
            ? Gio.SettingsSchemaSource.new_from_directory(schemaDir.get_path() ?? '', Gio.SettingsSchemaSource.get_default(), false)
            : Gio.SettingsSchemaSource.get_default();
        if (!schemaSource)
            throw new Error('no GSettings schema source');
        const ctx: PrefsContext = {
            settings: new SpawnSettings(this.getSettings(), schemaSource),
            extensionDir: this.path,
            window,
            metadata: this.metadata as unknown as Record<string, unknown>,
        };
        window.set_default_size(960, 760);
        const pages = PAGES.map(def => buildPage(ctx, def));
        for (const page of pages)
            window.add(page);

        // Remember the last visible page (`prefs-visible-page` indexes PAGES).
        const initial = pages[Math.min(Math.max(ctx.settings.get('prefs-visible-page'), 0), pages.length - 1)];
        if (initial)
            window.set_visible_page(initial);
        // A package update leaves the shell on the old code: say so (prefs/updateToast.ts).
        // `this.metadata` is what the running shell loaded (the OLD version); the file on disk is the installed one.
        showUpdateNoticeIfNeeded(window, installedVersion(this.path) ?? versionOf(this.metadata));
        // Spawn switched off or failed to start: say so (prefs/statusBanner.ts).
        showStatusBanner(ctx, this.uuid, `${String(this.metadata['url'] ?? '')}/issues`);
        // The key changed from outside (the menu's "Edit Shortcuts…" while this window is open): follow it.
        const follow = ctx.settings.raw.connect('changed::prefs-visible-page', () => {
            const page = pages[ctx.settings.get('prefs-visible-page')];
            if (page && page !== window.get_visible_page())
                window.set_visible_page(page);
        });
        window.connect('close-request', () => {
            ctx.settings.raw.disconnect(follow);
            return false;
        });
        window.connect('notify::visible-page', () => {
            const index = pages.findIndex(page => page === window.get_visible_page());
            if (index >= 0 && index !== ctx.settings.get('prefs-visible-page'))
                ctx.settings.set('prefs-visible-page', index);
        });
    }
}
