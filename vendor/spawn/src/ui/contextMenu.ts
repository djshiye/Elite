// AppContextMenu: the app right-click / Menu-key / Shift+F10 menu (and the folder menu).
//
// App menu = the shell's own AppMenu (open windows, New Window, desktop actions, discrete GPU,
// App Details in Software, Quit) plus Spawn items: Pin to / Unpin from Menu, Add to Folder
// (existing folders + New Folder), Remove from Folder, Hide from Menu (LayoutHost.hideApp; the layout shows the
// Undo banner). Pin, Unpin and Remove from Folder go through the layout too (it shows the Undo banner); New Folder opens the
// new folder with its name ready to type. Folder menu: Open, Rename, Delete Folder
// (the folder is dissolved: its apps move to the top level at the folder's slot, none is unpinned).
// It owns its PopupMenuManager so the grab stacks on top of the main popup's; a fresh menu is
// built for every open and destroyed on close. Mutations go through Services.pinned.
//
// Public API:
//   new AppContextMenu(scope, services, host)
//   menu.open(source: St.Widget, target: ContextTarget): void   popup at `source`
//   menu.close(): void
//   menu.isOpen: boolean
//   menu.unpin(id): void            the "Unpin from Menu" action (also Delete on a pinned entry, layout.ts)
//   ContextTarget: {kind: 'app', app: Shell.App, folderUuid?: string}
//                | {kind: 'folder', uuid: string}
//                | {kind: 'custom', id: string}           (pinned command entry or a pinned app whose
//                                                          .desktop file is gone: Unpin only)
//                | {kind: 'shortcut', entry, name, app?, open()}   (a right-pane shortcut: Open, New Window, Remove from Menu,
//                                                          Edit Shortcuts…)
//                | {kind: 'usercard'}                     (Menu Settings)

import Pango from 'gi://Pango';
import St from 'gi://St';
import Shell from 'gi://Shell';

import {gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';
import {AppMenu} from 'resource:///org/gnome/shell/ui/appMenu.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {error} from '../core/log.js';
import type {Scope} from '../core/scope.js';
import type {Services} from '../core/services.js';
import type {Entry} from '../core/settings.js';
import {friendlyAppName} from '../core/friendlyName.js';
import {uniqueFolderName} from './dnd.js';
import type {LayoutHost} from './layout.js';
import {applyTone, ownedScope} from './util.js';
import {closeMenu, openMenu, silenceSourceKeys} from './menuParams.js';

export type ContextTarget =
    | {kind: 'app'; app: Shell.App; folderUuid?: string}
    | {kind: 'folder'; uuid: string}
    | {kind: 'custom'; id: string}
    | {kind: 'shortcut'; entry: Entry; name: string; app: Shell.App | null; open(): void}
    | {kind: 'usercard'};

type MenuItems = PopupMenu.PopupMenu & {_getMenuItems(): PopupMenu.PopupBaseMenuItem[]};

export class AppContextMenu {
    private readonly _scope: Scope;
    private readonly _services: Services;
    private readonly _host: LayoutHost;
    private _openScope: {scope: Scope; release(): void} | null = null;
    private _menu: PopupMenu.PopupMenu | null = null;

    constructor(scope: Scope, services: Services, host: LayoutHost) {
        this._scope = scope;
        this._services = services;
        this._host = host;
        scope.add(() => this._teardown(), 'AppContextMenu');
    }

    get isOpen(): boolean {
        return this._menu?.isOpen ?? false;
    }

    open(source: St.Widget, target: ContextTarget): void {
        try {
            this._teardown();
            const owned = ownedScope(this._scope, 'context menu');
            const scope = owned.scope;
            this._openScope = owned;

            const menu = target.kind === 'app'
                ? this._buildAppMenu(source, target, scope)
                : this._buildSimpleMenu(source, target, scope);
            this._menu = menu;
            // The row's own keys (Return / Space / arrows) stay Spawn's, also after this menu is destroyed.
            silenceSourceKeys(menu);

            // The row the menu belongs to stays lit while it is open (the pointer is on the menu, so it would not be).
            source.add_style_class_name('spawn-context-source');
            let gone = false; // an unpin / pin rebuilds the row under the menu: touching a destroyed actor logs a CRITICAL
            const destroyId = source.connect('destroy', () => {
                gone = true;
            });
            scope.add(() => {
                if (gone)
                    return;
                source.disconnect(destroyId);
                source.remove_style_class_name('spawn-context-source');
            }, 'context source highlight');
            const manager = new PopupMenu.PopupMenuManager(source);
            Main.uiGroup.add_child(menu.actor);
            menu.actor.hide();
            menu.actor.add_style_class_name('spawn-context-menu');
            applyTone(menu.actor, menu.box);
            manager.addMenu(menu);
            scope.add(() => {
                manager.removeMenu(menu);
                menu.destroy();
            }, 'context menu actors');

            scope.connect(menu, 'open-state-changed', (_m: unknown, open: boolean) => {
                if (!open) {
                    // Defer: destroying inside the close notification re-enters the manager.
                    this._scope.idle(() => {
                        if (this._menu === menu)
                            this._teardown();
                    });
                }
            });
            scope.connect(menu, 'activate', (_m: unknown, item: {_spawnKeepOpen?: boolean}) => {
                if (!item._spawnKeepOpen)
                    this._scope.idle(() => this._host.close());
            });
            // The shell's PopupMenu leaves its key controller on the source row after it is destroyed, which would
            // eat Down / Return on that row (GNOME 51).
            silenceSourceKeys(menu);
            openMenu(menu);
        } catch (e) {
            error('context menu failed', e);
            this._teardown();
        }
    }

    /** "Unpin from Menu" (the app and command menus run it; the layout's Delete key too). */
    unpin(id: string, name?: string): void {
        const store = this._services.pinned;
        if (!this._host.unpin) {
            store.unpin(id);
            return;
        }
        // The layout's Undo banner needs a display name: the app's, else the pinned command's, else the id.
        let label = name;
        if (!label) {
            const entry = store.items(true).find(i => i.kind === 'custom' && i.entry.id === id);
            label = (entry?.kind === 'custom' && entry.entry.name) ||
                Shell.AppSystem.get_default().lookup_app(id)?.get_name() || friendlyAppName(id);
        }
        this._host.unpin(id, label);
    }

    close(): void {
        try {
            if (this._menu) closeMenu(this._menu, false);
        } catch (e) {
            error('context menu close failed', e);
        }
        this._teardown();
    }

    private _teardown(): void {
        const owned = this._openScope;
        this._openScope = null;
        this._menu = null;
        owned?.release();
    }

    private _buildAppMenu(source: St.Widget, target: Extract<ContextTarget, {kind: 'app'}>, scope: Scope): PopupMenu.PopupMenu {
        const menu = new AppMenu(source, St.Side.TOP, {showSingleWindows: true} as never) as MenuItems & AppMenu;
        menu.setApp(target.app);
        scope.add(() => menu.setApp(null as never), 'app menu app');

        const id = target.app.get_id();
        if (!id)
            return menu;
        const store = this._services.pinned;

        const mine: PopupMenu.PopupBaseMenuItem[] = [];
        const own = <T extends PopupMenu.PopupBaseMenuItem>(item: T): T => {
            (item as unknown as {_spawnKeepOpen: boolean})._spawnKeepOpen = true;
            mine.push(item);
            return item;
        };
        const action = (label: string, cb: () => void) => {
            const item = own(new PopupMenu.PopupMenuItem(label));
            item.connect('activate', () => cb());
            return item;
        };

        const appName = target.app.get_name() || id;
        // An app filed in a folder (also one found by search or in All Apps): the menu says "Remove from Folder",
        // not "Unpin", so it is not silently taken out of its folder.
        const inFolder = target.folderUuid ?? store.folderOf(id);
        // (The folder popup itself keeps Unpin as well, as before.)
        if (store.isPinned(id) && (!inFolder || target.folderUuid))
            action(_('Unpin from Menu'), () => this.unpin(id, appName));
        else if (!store.isPinned(id))
            action(_('Pin to Menu'), () => (this._host.pin ? this._host.pin(id, appName) : store.pin(id)));

        if (inFolder) {
            const folderUuid = inFolder;
            action(_('Remove from Folder'), () => (this._host.removeFromFolder
                ? this._host.removeFromFolder(folderUuid, id, appName)
                : store.removeFromFolder(folderUuid, id)));
        }

        const folders = store.items().filter(i => i.kind === 'folder' && i.uuid !== inFolder);
        const sub = own(new PopupMenu.PopupSubMenuMenuItem(_('Add to Folder')));
        for (const f of folders) {
            if (f.kind !== 'folder')
                continue;
            const uuid = f.uuid;
            const item = new PopupMenu.PopupMenuItem(f.name || _('Folder'));
            // Folder names are user text: keep the submenu from growing with a very long one.
            item.label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            item.label.set_style('max-width: 18em;');
            (item as unknown as {_spawnKeepOpen: boolean})._spawnKeepOpen = true;
            item.connect('activate', () => (this._host.addToFolder
                ? this._host.addToFolder(uuid, id, appName, f.name || _('Folder'))
                : store.addToFolder(uuid, id)));
            sub.menu.addMenuItem(item);
        }
        if (folders.length > 0)
            sub.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const create = new PopupMenu.PopupMenuItem(_('New Folder'));
        (create as unknown as {_spawnKeepOpen: boolean})._spawnKeepOpen = true;
        create.connect('activate', () => {
            if (inFolder)
                store.removeFromFolder(inFolder, id);
            const uuid = store.createFolder(uniqueFolderName(store), [id]);
            // Open the new folder with its name selected for typing (Escape keeps the default name).
            this._host.renameFolder?.(uuid);
        });
        sub.menu.addMenuItem(create);

        // Not for pinned commands or folders (they are not apps in the menu's lists). A pinned app that is hidden
        // stays pinned; hiding only takes it out of All Apps, the categories and Frequent.
        const app = target.app;
        if (this._host.hideApp && !this._services.settings.get('hidden-apps').includes(id))
            action(_('Hide from Menu'), () => this._host.hideApp?.(app));

        // Spawn items replace the (hidden) Pin-to-Dash slot.
        const slot = menu as unknown as {_toggleFavoriteItem?: PopupMenu.PopupBaseMenuItem};
        let at = slot._toggleFavoriteItem ? menu._getMenuItems().indexOf(slot._toggleFavoriteItem) : -1;
        if (at < 0)
            at = 0;
        mine.forEach((item, i) => menu.addMenuItem(item, at + i));
        return menu;
    }

    private _buildSimpleMenu(source: St.Widget, target: Exclude<ContextTarget, {kind: 'app'}>, scope: Scope): PopupMenu.PopupMenu {
        void scope;
        const menu = new PopupMenu.PopupMenu(source, 0.5, St.Side.TOP);
        const store = this._services.pinned;
        const add = (label: string, cb: () => void, keepOpen = true) => {
            const item = new PopupMenu.PopupMenuItem(label);
            (item as unknown as {_spawnKeepOpen: boolean})._spawnKeepOpen = keepOpen;
            item.connect('activate', () => cb());
            menu.addMenuItem(item);
        };
        if (target.kind === 'folder') {
            const uuid = target.uuid;
            add(_('Open'), () => this._host.openFolder?.(uuid));
            add(_('Rename'), () => this._host.renameFolder?.(uuid));
            add(_('Delete Folder'), () => (this._host.deleteFolder ? this._host.deleteFolder(uuid) : store.dissolveFolder(uuid)));
        } else if (target.kind === 'custom') {
            const id = target.id;
            const entry = store.items(true).find(i => i.kind === 'custom' && i.entry.id === id);
            const name = (entry?.kind === 'custom' && entry.entry.name) || friendlyAppName(id);
            add(_('Unpin from Menu'), () => this.unpin(id, name));
        } else if (target.kind === 'shortcut') {
            const {entry, name, app} = target;
            // Open closes the menu itself where it should (All Apps keeps it open), so no automatic close here.
            add(_('Open'), () => this._scope.idle(() => target.open()));
            if (app?.can_open_new_window())
                add(_('New Window'), () => this._scope.idle(() => {
                    this._host.close();
                    app.open_new_window(-1);
                }));
            add(_('Remove from Menu'), () => (this._host.removeShortcut ? this._host.removeShortcut(entry, name) : undefined));
            menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            add(_('Edit Shortcuts…'), () => this._scope.idle(() => this._host.openSettings?.(true)));
        } else {
            add(_('Menu Settings'), () => this._scope.idle(() => this._host.openSettings?.(false)));
        }
        return menu;
    }
}
