// Editable lists of aa{ss} entries (pinned apps, shortcuts, folder contents) for the prefs UI.
//
// Public API:
//   EntrySource                   {get(): Entry[], set(v: Entry[]): void, keys: SettingKey[] | null, folder?: FolderSettings}
//   createEntryList(ctx, opts)    Adw.PreferencesGroup with one row per entry: reorder (up/down),
//                                 delete, folder rename / contents; an "Add" menu depending on `kind`.
//                                 Rows are rebuilt on every change, keyboard focus is put back on the
//                                 button that was used. An app can be pinned only once (top level or
//                                 in exactly one folder); damaged folder ids show a removable row.
//   describeEntry(entry, ctx?)    {title, subtitle?, icon: Gio.Icon | string}  (ctx resolves 'Spawn_SpawnIcon'; with a ctx the
//                                 .desktop lookup of an id is made once per window, so an app installed or removed
//                                 while Preferences is open shows its old state until it is reopened)
//   chooseApplication(ctx, exclude, cb)   "Add Application" dialog: the first rows are built before it is shown, the
//                                 rest in idle batches (all apps stay searchable, the count covers all of them)
//   kinds: 'pinned' | 'folder' | 'directory' | 'application' | 'context' (button context menu: apps,
//          built-in Spawn items, separators)

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix?version=2.0';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

import {ContextMenuId, ShortcutId, SPAWN_ICON} from '../core/constants.js';
import {reinsertAt} from '../core/entries.js';
import {isValidFolderId} from '../core/folderId.js';
import {friendlyAppName} from '../core/friendlyName.js';
import {resolveButtonIcon} from '../core/icons.js';
import type {Entry, FolderSettings, SettingKey} from '../core/settings.js';
import {commandHint} from './commandCheck.js';
import type {PrefsContext} from './context.js';
import {connectDisposable, label, listIcon, onWindowClose, resetButton, resetWithUndo, toast, trackSubpageDisposer} from './widgets.js';

export type ListKind = 'pinned' | 'folder' | 'directory' | 'application' | 'context';

export interface EntrySource {
    get(): Entry[];
    set(value: Entry[]): void;
    /** Main-schema keys to watch, or null to watch `folder`. */
    keys: SettingKey[] | null;
    folder?: FolderSettings;
}

export interface EntryListOptions {
    title: string;
    description?: string;
    kind: ListKind;
    source: EntrySource;
    /** Adds a Reset button that restores the schema default of the (single) watched key. */
    reset?: boolean;
    /** Dialog hosting the list: its change handlers are dropped when it closes. */
    lifetime?: Adw.Dialog;
}

interface Builtin {
    id: string;
    title: string;
    icon: string;
}

const DIRECTORIES: readonly Builtin[] = [
    {id: ShortcutId.HOME, title: 'Home', icon: 'user-home-symbolic'},
    {id: ShortcutId.DOCUMENTS, title: 'Documents', icon: 'folder-documents-symbolic'},
    {id: ShortcutId.DOWNLOADS, title: 'Downloads', icon: 'folder-download-symbolic'},
    {id: ShortcutId.MUSIC, title: 'Music', icon: 'folder-music-symbolic'},
    {id: ShortcutId.PICTURES, title: 'Pictures', icon: 'folder-pictures-symbolic'},
    {id: ShortcutId.VIDEOS, title: 'Videos', icon: 'folder-videos-symbolic'},
    {id: ShortcutId.COMPUTER, title: 'Computer', icon: 'computer-symbolic'},
    {id: ShortcutId.NETWORK, title: 'Network', icon: 'network-workgroup-symbolic'},
    {id: ShortcutId.RECENT, title: 'Recent', icon: 'document-open-recent-symbolic'},
];

const ACTIONS: readonly Builtin[] = [
    {id: ShortcutId.SOFTWARE, title: 'Software', icon: 'org.gnome.Software-symbolic'},
    {id: ShortcutId.ACTIVITIES_OVERVIEW, title: 'Activities Overview', icon: 'view-fullscreen-symbolic'},
    {id: ShortcutId.SHOW_ALL_APPS, title: 'Show All Applications', icon: 'view-app-grid-symbolic'},
    {id: ShortcutId.RUN_COMMAND, title: 'Run Command', icon: 'system-run-symbolic'},
    {id: ShortcutId.SHOW_DESKTOP, title: 'Show Desktop', icon: 'user-desktop-symbolic'},
];

/** Built-in items only the button context menu knows (ids in core/constants.ts ContextMenuId). */
const CONTEXT_ACTIONS: readonly Builtin[] = [
    {id: ContextMenuId.SETTINGS, title: 'Spawn Settings', icon: SPAWN_ICON},
    {id: ContextMenuId.PANEL_EXTENSION_SETTINGS, title: 'Panel Extension Settings', icon: 'application-x-addon-symbolic'},
    {id: ContextMenuId.OPEN_RUNNER, title: 'Open Runner', icon: 'system-search-symbolic'},
    {id: ShortcutId.SHOW_DESKTOP, title: 'Show Desktop', icon: 'user-desktop-symbolic'},
    {id: ShortcutId.ACTIVITIES_OVERVIEW, title: 'Activities Overview', icon: 'view-fullscreen-symbolic'},
    {id: ShortcutId.SHOW_ALL_APPS, title: 'Show All Applications', icon: 'view-app-grid-symbolic'},
    {id: ShortcutId.RUN_COMMAND, title: 'Run Command', icon: 'system-run-symbolic'},
    {id: ShortcutId.SOFTWARE, title: 'Software', icon: 'org.gnome.Software-symbolic'},
];

const CONTEXT_POWER: readonly Builtin[] = [
    {id: ShortcutId.POWER_OPTIONS, title: 'Power Options', icon: 'system-shutdown-symbolic'},
    {id: ShortcutId.LOCK, title: 'Lock', icon: 'system-lock-screen-symbolic'},
    {id: ShortcutId.LOG_OUT, title: 'Log Out', icon: 'system-log-out-symbolic'},
    {id: ShortcutId.SWITCH_USER, title: 'Switch User', icon: 'system-switch-user-symbolic'},
    {id: ShortcutId.SUSPEND, title: 'Suspend', icon: 'media-playback-pause-symbolic'},
    {id: ShortcutId.HYBRID_SLEEP, title: 'Hybrid Sleep', icon: 'weather-clear-night-symbolic'},
    {id: ShortcutId.HIBERNATE, title: 'Hibernate', icon: 'drive-harddisk-symbolic'},
    {id: ShortcutId.RESTART, title: 'Restart', icon: 'view-refresh-symbolic'},
    {id: ShortcutId.POWER_OFF, title: 'Power Off', icon: 'system-shutdown-symbolic'},
];

const BUILTINS = new Map<string, Builtin>([
    ...DIRECTORIES,
    ...ACTIONS,
    ...CONTEXT_ACTIONS,
    ...CONTEXT_POWER,
    {id: ShortcutId.SEPARATOR, title: 'Separator', icon: 'list-remove-symbolic'},
    {id: ShortcutId.SPACER, title: 'Spacer', icon: 'list-remove-symbolic'},
    {id: ShortcutId.POWER_OPTIONS, title: 'Power Options', icon: 'system-shutdown-symbolic'},
].map((b): [string, Builtin] => [b.id, b]));

/** 'Spawn_SpawnIcon': the panel button's own icon (`menu-button-icon`), like the context menu shows it. */
function spawnIcon(ctx: PrefsContext | undefined): Gio.Icon | string {
    if (!ctx)
        return 'start-here-symbolic';
    const resolved = resolveButtonIcon(ctx.settings.get('menu-button-icon'), `${ctx.extensionDir}/data/icons`);
    if (resolved.kind === 'file')
        return Gio.FileIcon.new(Gio.File.new_for_path(resolved.path));
    return resolved.name.trim() === '' ? 'start-here-symbolic' : resolved.name;
}

interface AppLook {
    name: string;
    icon: Gio.Icon | null;
}

/** The .desktop lookups made so far, per Preferences window (null = not installed). */
const appLooks = new WeakMap<PrefsContext, Map<string, AppLook | null>>();

function appLook(id: string, ctx: PrefsContext | undefined): AppLook | null {
    const lookup = (): AppLook | null => {
        const info = GioUnix.DesktopAppInfo.new(id);
        return info ? {name: info.get_display_name(), icon: info.get_icon()} : null;
    };
    if (!ctx)
        return lookup();
    let looks = appLooks.get(ctx);
    if (!looks)
        appLooks.set(ctx, looks = new Map());
    if (!looks.has(id))
        looks.set(id, lookup());
    return looks.get(id) ?? null;
}

export function describeEntry(entry: Entry, ctx?: PrefsContext): {title: string; subtitle?: string; tooltip?: string; icon: Gio.Icon | string} {
    if (entry.isFolder === 'true')
        return {title: entry.name || 'Folder', subtitle: 'Folder', icon: 'folder-symbolic'};
    const builtin = BUILTINS.get(entry.id);
    if (builtin) {
        const icon = builtin.icon === SPAWN_ICON || entry.icon === SPAWN_ICON ? spawnIcon(ctx) : builtin.icon;
        return {title: entry.name || builtin.title, icon};
    }
    if (entry.id.endsWith('.desktop')) {
        const info = appLook(entry.id, ctx);
        if (info)
            return {title: entry.name || info.name, tooltip: entry.id, icon: info.icon ?? 'application-x-executable'};
        return {title: entry.name || friendlyAppName(entry.id), subtitle: 'Not installed', tooltip: entry.id, icon: 'dialog-question-symbolic'};
    }
    return {title: entry.name || entry.id, subtitle: entry.id, icon: entry.icon && !entry.icon.startsWith('Spawn_') ? entry.icon : 'application-x-executable-symbolic'};
}

function clearGroup(group: Adw.PreferencesGroup, rows: Gtk.Widget[]): void {
    for (const row of rows.splice(0))
        group.remove(row);
}

function flatButton(icon: string, tooltip: string, name = tooltip): Gtk.Button {
    const button = new Gtk.Button({icon_name: icon, tooltip_text: tooltip, valign: Gtk.Align.CENTER, css_classes: ['flat']});
    label(button, name);
    return button;
}

/** Asks for one line of text. */
export function promptText(ctx: PrefsContext, heading: string, initial: string, accept: string, cb: (text: string) => void): void {
    const dialog = new Adw.AlertDialog({heading});
    const entry = new Gtk.Entry({text: initial, activates_default: true});
    label(entry, heading);
    dialog.set_extra_child(entry);
    dialog.add_response('cancel', 'Cancel');
    dialog.add_response('ok', accept);
    dialog.set_response_appearance('ok', Adw.ResponseAppearance.SUGGESTED);
    dialog.set_default_response('ok');
    dialog.set_close_response('cancel');
    dialog.connect('response', (_d: Adw.AlertDialog, id: string) => {
        const text = entry.text.trim();
        if (id === 'ok' && text !== '')
            cb(text);
    });
    dialog.present(ctx.window);
}

function confirm(ctx: PrefsContext, heading: string, body: string, accept: string, cb: () => void): void {
    const dialog = new Adw.AlertDialog({heading, body});
    dialog.add_response('cancel', 'Cancel');
    dialog.add_response('ok', accept);
    dialog.set_response_appearance('ok', Adw.ResponseAppearance.DESTRUCTIVE);
    dialog.set_close_response('cancel');
    dialog.connect('response', (_d: Adw.AlertDialog, id: string) => {
        if (id === 'ok')
            cb();
    });
    dialog.present(ctx.window);
}

/** Searchable list of installed applications. */
export function chooseApplication(ctx: PrefsContext, exclude: ReadonlySet<string>, cb: (id: string) => void): void {
    const dialog = new Adw.Dialog({title: 'Add Application', content_width: 440, content_height: 560});
    const toolbar = new Adw.ToolbarView();
    toolbar.add_top_bar(new Adw.HeaderBar());
    const search = new Gtk.SearchEntry({placeholder_text: 'Search applications', hexpand: true});
    label(search, 'Search applications');
    // Edge-to-edge rows scroll cleanly under the search bar and out of the dialog's bottom edge; a boxed list
    // would be cut off mid-row with no padding there.
    const list = new Gtk.ListBox({selection_mode: Gtk.SelectionMode.NONE, show_separators: true});
    label(list, 'Applications');
    const collator = new Intl.Collator();
    const apps = Gio.AppInfo.get_all()
        .filter(app => app.should_show() && app.get_id() && !exclude.has(app.get_id() as string))
        .map(app => ({app, name: app.get_display_name()}))
        .sort((a, b) => collator.compare(a.name, b.name));
    const texts = apps.map(({app, name}) => `${name} ${app.get_id()}`.toLowerCase());
    const rows = new Map<Gtk.Widget, string>();
    const addRow = (index: number): void => {
        const {app, name} = apps[index] as {app: Gio.AppInfo; name: string};
        const row = new Adw.ActionRow({title: GLib.markup_escape_text(name, -1), activatable: true});
        const desc = app.get_description();
        if (desc)
            row.set_subtitle(GLib.markup_escape_text(desc, -1));
        row.set_subtitle_lines(1);
        const icon = app.get_icon();
        row.add_prefix(listIcon(icon ?? 'application-x-executable'));
        row.connect('activated', () => {
            dialog.close();
            cb(app.get_id() as string);
        });
        list.append(row);
        rows.set(row, texts[index] as string);
    };
    // Two hundred rows with icons take a while: the first screenful is built before the dialog opens, the rest
    // in idle batches (the filter and the count work on `texts`, so every app is searchable at once).
    const FIRST_ROWS = 24;
    const BATCH_ROWS = 24;
    let built = 0;
    const buildRows = (limit: number): void => {
        for (const end = Math.min(apps.length, built + limit); built < end; built++)
            addRow(built);
    };
    buildRows(FIRST_ROWS);
    let idle = 0;
    if (built < apps.length) {
        idle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            buildRows(BATCH_ROWS);
            if (built < apps.length)
                return GLib.SOURCE_CONTINUE;
            idle = 0;
            return GLib.SOURCE_REMOVE;
        });
        dialog.connect('closed', () => {
            if (idle !== 0)
                GLib.source_remove(idle);
            idle = 0;
        });
    }
    list.set_filter_func(row => {
        const q = search.text.trim().toLowerCase();
        return q === '' || (rows.get(row) ?? '').includes(q);
    });
    // A bottom bar with the count gives the list a clear end: rows scroll under a divider, never off a bare edge.
    const count = new Gtk.Label({css_classes: ['dim-label', 'caption'], margin_top: 6, margin_bottom: 6});
    const showCount = (): void => {
        const q = search.text.trim().toLowerCase();
        const shown = texts.filter(text => q === '' || text.includes(q)).length;
        count.set_label(shown === 1 ? '1 application' : `${shown} applications`);
    };
    showCount();
    search.connect('search-changed', () => {
        list.invalidate_filter();
        showCount();
    });
    const scroller = new Gtk.ScrolledWindow({vexpand: true, hscrollbar_policy: Gtk.PolicyType.NEVER, child: list});
    const searchBar = new Gtk.Box({css_classes: ['toolbar']});
    searchBar.append(search);
    toolbar.add_top_bar(searchBar);
    toolbar.set_content(scroller);
    toolbar.add_bottom_bar(count);
    toolbar.set_top_bar_style(Adw.ToolbarStyle.RAISED);
    toolbar.set_bottom_bar_style(Adw.ToolbarStyle.RAISED);
    dialog.set_child(toolbar);
    dialog.set_focus(search);
    dialog.present(ctx.window);
}

function chooseFolderPath(ctx: PrefsContext, cb: (path: string) => void): void {
    const chooser = new Gtk.FileDialog({title: 'Choose a folder'});
    chooser.select_folder(ctx.window, null, (_d: Gtk.FileDialog | null, res: Gio.AsyncResult) => {
        try {
            const path = chooser.select_folder_finish(res)?.get_path();
            if (path)
                cb(path);
        } catch (e) {
            if (!(e instanceof GLib.Error) || !e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED))
                toast(ctx, `Could not use that folder: ${(e as Error).message}`);
        }
    });
}

/** The Add / Edit Command dialog. Add stays disabled while the command is empty; an unknown program is only a hint. */
function promptCommand(ctx: PrefsContext, cb: (name: string, command: string) => void, initial?: {name: string; command: string}): void {
    const editing = initial !== undefined;
    const dialog = new Adw.AlertDialog({heading: editing ? 'Edit Command' : 'Add Command'});
    const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 6});
    const name = new Gtk.Entry({placeholder_text: 'Name', text: initial?.name ?? ''});
    const command = new Gtk.Entry({placeholder_text: 'Command, e.g. gnome-calculator', activates_default: true, text: initial?.command ?? ''});
    const hint = new Gtk.Label({css_classes: ['warning', 'caption'], halign: Gtk.Align.START, wrap: true, xalign: 0, visible: false});
    label(name, 'Name');
    label(command, 'Command');
    box.append(name);
    box.append(command);
    box.append(hint);
    dialog.set_extra_child(box);
    dialog.add_response('cancel', 'Cancel');
    dialog.add_response('ok', editing ? 'Save' : 'Add');
    dialog.set_response_appearance('ok', Adw.ResponseAppearance.SUGGESTED);
    dialog.set_default_response('ok');
    dialog.set_close_response('cancel');
    const sync = (): void => {
        dialog.set_response_enabled('ok', command.text.trim() !== '');
        const problem = commandHint(command.text);
        hint.set_label(problem ?? '');
        hint.set_visible(problem !== null);
    };
    sync();
    command.connect('changed', sync);
    dialog.connect('response', (_d: Adw.AlertDialog, id: string) => {
        if (id === 'ok' && command.text.trim() !== '')
            cb(name.text.trim() || command.text.trim(), command.text.trim());
    });
    dialog.present(ctx.window);
}

function menuModel(kind: ListKind): Gio.Menu {
    const menu = new Gio.Menu();
    const addBuiltins = (label: string, items: readonly Builtin[]): void => {
        const sub = new Gio.Menu();
        for (const b of items)
            sub.append(b.title, `list.builtin('${b.id}')`);
        menu.append_submenu(label, sub);
    };
    if (kind !== 'directory')
        menu.append('Application…', 'list.app');
    if (kind === 'pinned')
        menu.append('New folder…', 'list.folder');
    if (kind === 'directory') {
        addBuiltins('Standard folders', DIRECTORIES);
        menu.append('Other folder…', 'list.path');
    }
    if (kind === 'application') {
        addBuiltins('Built-in items', ACTIONS);
        menu.append('Command…', 'list.command');
        menu.append('Separator', `list.builtin('${ShortcutId.SEPARATOR}')`);
    }
    if (kind === 'context') {
        addBuiltins('Spawn and shell', CONTEXT_ACTIONS);
        addBuiltins('Places', DIRECTORIES);
        addBuiltins('Power', CONTEXT_POWER);
        menu.append('Separator', `list.builtin('${ShortcutId.SEPARATOR}')`);
    }
    return menu;
}

export function createEntryList(ctx: PrefsContext, opts: EntryListOptions): Adw.PreferencesGroup {
    const {source, kind} = opts;
    const group = new Adw.PreferencesGroup({title: opts.title});
    if (opts.description)
        group.set_description(opts.description);
    const rows: Gtk.Widget[] = [];
    // Focus bookkeeping: rows are rebuilt on every change, so the button that was used is found again.
    const buttons = new Map<string, Gtk.Widget>();
    let pendingFocus: string[] | null = null;
    let addRef: Gtk.Widget | null = null;

    const items = (): Entry[] => source.get();
    const put = (list: Entry[]): void => source.set(list);
    /** Ids pinned anywhere (top level and every folder) for the lists that must not repeat an app. */
    const pinnedEverywhere = (): Set<string> => {
        const ids = new Set<string>(items().map(e => e.id));
        if (kind !== 'pinned' && kind !== 'folder')
            return ids;
        for (const e of ctx.settings.get('pinned-apps')) {
            ids.add(e.id);
            if (e.isFolder === 'true' && isValidFolderId(e.id))
                ctx.settings.folder(e.id).pinnedApps.forEach(a => ids.add(a.id));
        }
        return ids;
    };
    const has = (id: string): boolean => pinnedEverywhere().has(id);
    const add = (entry: Entry): void => {
        if (entry.id !== ShortcutId.SEPARATOR && has(entry.id)) {
            toast(ctx, 'Already in the list');
            return;
        }
        put([...items(), entry]);
    };
    const move = (index: number, delta: number): void => {
        const list = items();
        const target = index + delta;
        if (target < 0 || target >= list.length)
            return;
        const [entry] = list.splice(index, 1);
        list.splice(target, 0, entry as Entry);
        const same = delta < 0 ? 'up' : 'down';
        pendingFocus = [`${same}:${target}`, `${delta < 0 ? 'down' : 'up'}:${target}`];
        put(list);
    };
    const remove = (index: number): void => {
        const list = items();
        const [entry] = list.splice(index, 1);
        if (!entry)
            return;
        // A deleted folder's name and contents are snapshotted so Undo can bring them back too.
        const folderId = entry.isFolder === 'true' && isValidFolderId(entry.id) ? entry.id : null;
        const saved = folderId ? ctx.settings.snapshot([], [folderId]) : null;
        if (folderId)
            ctx.settings.deleteFolder(folderId);
        pendingFocus = [`del:${Math.min(index, list.length - 1)}`, 'add'];
        put(list);
        // Undo puts back only this entry, into the list as it is then: later removals, moves and additions stay.
        toast(ctx, `Removed “${describeEntry(entry, ctx).title}”`, () => {
            const current = items();
            // Already back (pinned again, or re-added): never write a duplicate.
            const present = entry.id !== ShortcutId.SEPARATOR &&
                (folderId ? current.some(e => e.id === entry.id) : has(entry.id));
            if (present)
                return;
            if (saved)
                ctx.settings.restore(saved);
            put(reinsertAt(current, entry, index));
        });
    };

    /** Commands and places the user typed in; apps, built-in items and folders are not edited here. */
    const isEditable = (entry: Entry): boolean =>
        entry.isFolder !== 'true' && !entry.id.endsWith('.desktop') && !BUILTINS.has(entry.id) && !entry.id.startsWith('Spawn_') &&
        (kind === 'directory' || kind === 'application' || kind === 'context');
    const replace = (entry: Entry, next: Entry): void => {
        const list = items();
        const at = list.indexOf(entry) >= 0 ? list.indexOf(entry) : list.findIndex(e => e.id === entry.id);
        if (at < 0)
            return;
        list[at] = next;
        pendingFocus = [`edit:${at}`];
        put(list);
    };
    const editEntry = (entry: Entry): void => {
        if (kind === 'directory')
            promptText(ctx, 'Rename Folder Shortcut', entry.name ?? GLib.path_get_basename(entry.id), 'Save', name => replace(entry, {...entry, name}));
        else
            promptCommand(ctx, (name, command) => replace(entry, {...entry, id: command, name}), {name: entry.name ?? '', command: entry.id});
    };

    const restoreFocus = (): void => {
        const wanted = pendingFocus;
        pendingFocus = null;
        const target = wanted?.map(k => (k === 'add' ? addRef : buttons.get(k))).find(b => b?.get_sensitive());
        if (target)
            GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                target.grab_focus();
                return GLib.SOURCE_REMOVE;
            });
    };

    const build = (): void => {
        clearGroup(group, rows);
        buttons.clear();
        const list = items();
        if (list.length === 0) {
            const empty = new Adw.ActionRow({title: 'Nothing here yet', sensitive: false});
            group.add(empty);
            rows.push(empty);
            restoreFocus();
            return;
        }
        list.forEach((entry, index) => {
            const damaged = entry.isFolder === 'true' && !isValidFolderId(entry.id);
            const d = damaged ?
                {title: entry.name || 'Folder', subtitle: 'Damaged folder entry, remove it', icon: 'dialog-warning-symbolic'} :
                describeEntry(entry, ctx);
            const row = new Adw.ActionRow({title: GLib.markup_escape_text(d.title, -1)});
            if (d.subtitle)
                row.set_subtitle(GLib.markup_escape_text(d.subtitle, -1));
            if ('tooltip' in d && d.tooltip)
                row.set_tooltip_text(d.tooltip);
            row.add_prefix(listIcon(d.icon));

            if (entry.isFolder === 'true' && !damaged) {
                const contents = flatButton('view-list-symbolic', 'Edit apps in this folder', `Edit apps in ${entry.name || 'this folder'}`);
                contents.connect('clicked', () => openFolderEditor(ctx, entry.id, entry.name ?? '', build));
                const rename = flatButton('document-edit-symbolic', 'Rename folder', `Rename ${entry.name || 'folder'}`);
                rename.connect('clicked', () => promptText(ctx, 'Rename Folder', entry.name ?? '', 'Rename', name => {
                    const next = items();
                    const target = next.find(e => e.id === entry.id);
                    if (target) {
                        target.name = name;
                        ctx.settings.folder(entry.id).name = name;
                        put(next);
                    }
                }));
                row.add_suffix(contents);
                row.add_suffix(rename);
                const count = ctx.settings.folder(entry.id).pinnedApps.length;
                row.set_subtitle(`Folder, ${count} ${count === 1 ? 'app' : 'apps'}`);
            }

            if (isEditable(entry)) {
                const edit = flatButton('document-edit-symbolic', 'Edit', `Edit ${d.title}`);
                edit.connect('clicked', () => editEntry(entry));
                buttons.set(`edit:${index}`, edit);
                row.add_suffix(edit);
            }

            const up = flatButton('go-up-symbolic', 'Move up', `Move ${d.title} up`);
            up.set_sensitive(index > 0);
            up.connect('clicked', () => move(index, -1));
            const down = flatButton('go-down-symbolic', 'Move down', `Move ${d.title} down`);
            down.set_sensitive(index < list.length - 1);
            down.connect('clicked', () => move(index, 1));
            const del = flatButton('user-trash-symbolic', 'Remove', `Remove ${d.title}`);
            buttons.set(`up:${index}`, up);
            buttons.set(`down:${index}`, down);
            buttons.set(`del:${index}`, del);
            del.connect('clicked', () => {
                if (entry.isFolder === 'true' && !damaged) {
                    confirm(ctx, `Delete folder "${entry.name ?? ''}"?`, 'The apps inside it are unpinned.', 'Delete', () => remove(index));
                } else {
                    remove(index);
                }
            });
            row.add_suffix(up);
            row.add_suffix(down);
            row.add_suffix(del);
            group.add(row);
            rows.push(row);
        });
        restoreFocus();
    };
    build();

    // Observe the settings behind the list so edits made elsewhere show up.
    const raw = source.folder ? source.folder.raw : ctx.settings.raw;
    const watchKeys = source.keys ?? ['pinned-apps'];
    const disposeSignals = connectDisposable(raw, source.folder ? [['changed', build]] : watchKeys.map(k => [`changed::${k}`, build] as const));
    // A list in a dialog is dropped (and no longer kept alive by the window) when its dialog closes.
    const unregister = onWindowClose(ctx, disposeSignals);
    const dispose = (): void => {
        disposeSignals();
        unregister();
    };
    trackSubpageDisposer(dispose); // a list in a sub-page: released when that page is opened again
    group.connect('destroy', dispose);
    opts.lifetime?.connect('closed', dispose);

    // "Add" menu.
    const actions = new Gio.SimpleActionGroup();
    const act = (name: string, cb: (param: GLib.Variant | null) => void, withParam = false): void => {
        const a = withParam ? new Gio.SimpleAction({name, parameter_type: GLib.VariantType.new('s')}) : new Gio.SimpleAction({name});
        a.connect('activate', (_a: Gio.SimpleAction, param: GLib.Variant | null) => cb(param));
        actions.add_action(a);
    };
    act('app', () => {
        chooseApplication(ctx, pinnedEverywhere(), id => add({id}));
    });
    act('folder', () => promptText(ctx, 'New Folder', '', 'Create', name => {
        const uuid = GLib.uuid_string_random();
        const folder = ctx.settings.folder(uuid);
        folder.name = name;
        folder.pinnedApps = [];
        put([...items(), {id: uuid, name, isFolder: 'true'}]);
    }));
    act('builtin', param => {
        const id = param?.get_string()[0] ?? '';
        const b = BUILTINS.get(id);
        if (!b)
            return;
        if (id === ShortcutId.SEPARATOR)
            add({id, name: 'Separator', icon: 'list-remove-symbolic'});
        else if (kind === 'directory')
            add({id, name: b.title, icon: id});
        else if (kind === 'context')
            add({id, name: b.title, icon: b.icon});
        else
            add({id, name: b.title});
    }, true);
    act('path', () => chooseFolderPath(ctx, path => add({id: path, name: GLib.path_get_basename(path), icon: 'folder-symbolic'})));
    act('command', () => promptCommand(ctx, (name, command) => add({id: command, name, icon: 'utilities-terminal-symbolic'})));
    group.insert_action_group('list', actions);

    const addButton = new Gtk.MenuButton({
        icon_name: 'list-add-symbolic',
        tooltip_text: 'Add',
        valign: Gtk.Align.CENTER,
        css_classes: ['flat'],
        menu_model: menuModel(kind),
    });
    label(addButton, `Add to ${opts.title}`);
    addRef = addButton;
    if (opts.reset && source.keys?.length === 1) {
        const key = source.keys[0] as SettingKey;
        const folderIdsNow = (): string[] => (kind === 'pinned' ? items().filter(e => e.isFolder === 'true' && isValidFolderId(e.id)).map(e => e.id) : []);
        const reset = resetButton(ctx, opts.title, [key], () => resetWithUndo(ctx, [key], `${opts.title} reset to defaults`, folderIdsNow()));
        const box = new Gtk.Box({orientation: Gtk.Orientation.HORIZONTAL, spacing: 6});
        box.append(reset);
        box.append(addButton);
        group.set_header_suffix(box);
    } else {
        group.set_header_suffix(addButton);
    }
    return group;
}

/** Folder contents dialog; `onClosed` lets the list that opened it refresh its "N apps" subtitle. */
export function openFolderEditor(ctx: PrefsContext, uuid: string, name: string, onClosed?: () => void): void {
    if (!isValidFolderId(uuid)) {
        toast(ctx, 'This folder entry is damaged');
        return;
    }
    const folder = ctx.settings.folder(uuid);
    const dialog = new Adw.Dialog({title: name || 'Folder', content_width: 520, content_height: 520});
    const toolbar = new Adw.ToolbarView();
    toolbar.add_top_bar(new Adw.HeaderBar());
    const page = new Adw.PreferencesPage();
    page.add(createEntryList(ctx, {
        title: 'Apps in this folder',
        kind: 'folder',
        source: {get: () => folder.pinnedApps, set: v => { folder.pinnedApps = v; }, keys: null, folder},
        lifetime: dialog,
    }));
    toolbar.set_content(page);
    dialog.set_child(toolbar);
    if (onClosed)
        dialog.connect('closed', onClosed);
    dialog.present(ctx.window);
}
