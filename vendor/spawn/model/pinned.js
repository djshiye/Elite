// PinnedStore: pinned apps and folders over `pinned-apps` + the relocatable folder
// schema (folders/<uuid>/). Value formats are described in docs/SETTINGS.md:
// app = {id: 'x.desktop'}, folder = {id: '<uuid>', name, isFolder: 'true'},
// custom item = {id, name, icon}. The pure list manipulation lives in pinnedOps.ts
// (unit-tested); this class reads a snapshot, applies one op and writes back only what
// changed.
//
// Public API:
//   new PinnedStore(scope, settings, opts?)         opts: {exists?, newUuid?} (tests)
//   store.items(includeMissing?): PinnedItem[]      top level, in order
//   store.folderApps(uuid, includeMissing?): Entry[]
//   store.isPinned(id): boolean                     anywhere, including inside folders
//   store.folderOf(id): string | null               the folder `id` is pinned in (null: top level or not pinned)
//   store.pin(id, index?): void
//   store.unpin(id): void                           also removes it from a folder
//   store.move(fromIndex, toIndex): void            reorder top level
//   store.moveShown(fromIndex, toIndex): void       reorder top level; indices into items(true), i.e. what the
//                                                   menu shows (ghosts included, an entry listed twice by a
//                                                   hand-edit shown once, at its first occurrence): keyboard reordering
//   store.moveInFolder(uuid, fromIndex, toIndex): void  reorder inside a folder; indices into folderApps(uuid, true)
//   store.captureFolder(uuid): FolderUndo | null    state dissolveFolder(uuid) is about to change
//   store.captureState(name): FolderUndo            the whole pinned list + every folder, before any pin / unpin /
//                                                   remove-from-folder (restoreFolder puts every app back in its slot)
//   store.markDissolved(undo) / store.isUnchangedSince(undo)  remember / check the list right after the dissolve
//   store.restoreFolder(undo): boolean              put the folder back exactly (uuid, name, apps in order, slot) and
//                                                   take the apps it released off the top level; false (nothing
//                                                   written) when the list changed since markDissolved
//   store.createFolder(name, ids, index?): string   returns the new uuid; ids move into it
//   store.renameFolder(uuid, name): void
//   store.deleteFolder(uuid): void                  contained apps are unpinned
//   store.dissolveFolder(uuid): void                folder removed, its apps move to the top level
//                                                   at the folder's slot (menu "Delete Folder")
//   store.invalidate(): void                        forget cached "desktop file exists" answers
//                                                   (Services calls it on Shell.AppSystem 'installed-changed')
//   store.addToFolder(uuid, id, index?): void       moves from top level / other folder
//   store.removeFromFolder(uuid, id, toIndex?): void  moves the app back to the top level
//   store.onChanged(scope, cb)                      cb() when pinned-apps or any folder changes
//
// Missing apps: an app entry whose desktop file no longer exists is NEVER deleted from
// settings (the app may come back, e.g. an unmounted Flatpak remote). items() and
// folderApps() leave such entries out unless `includeMissing` is true, in which case app
// items carry `missing: true`. All index arguments of the methods above refer to the list
// returned by items() WITHOUT missing entries (what the UI shows), and index semantics
// are those documented in pinnedOps.ts (index into the list before the operation).
import GLib from 'gi://GLib';
import GioUnix from 'gi://GioUnix';
import { Scope } from '../core/scope.js';
import { debounce } from '../core/debounce.js';
import { isValidFolderId } from '../core/folderId.js';
import * as ops from './pinnedOps.js';
const EXTERNAL_COALESCE_MS = 30;
function isAppEntry(e) {
    return !ops.isFolderEntry(e) && e.id.endsWith('.desktop') && !e.name;
}
function sameEntries(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
}
export class PinnedStore {
    _scope;
    _settings;
    _exists;
    _existsCache = new Map();
    _newUuid;
    _folders = new Map();
    _listeners = new Set();
    _writing = 0;
    /** The sanitised pinned list and folder lists as last read; dropped by every change to them (see _forget). */
    _cache = null;
    _externalEmit;
    constructor(scope, settings, opts = {}) {
        this._scope = scope;
        this._settings = settings;
        this._exists = opts.exists ?? (id => this._desktopFileExists(id));
        this._newUuid = opts.newUuid ?? (() => GLib.uuid_string_random());
        this._externalEmit = debounce(scope, EXTERNAL_COALESCE_MS, () => this._emit());
        settings.onChanged(scope, ['pinned-apps'], () => {
            this._cache = null;
            if (this._writing > 0)
                return;
            this._watchFolders(this._settings.get('pinned-apps'));
            this._externalEmit.call();
        });
        scope.add(() => {
            for (const w of [...this._folders.values()])
                w.release();
            this._folders.clear();
            this._listeners.clear();
        }, 'pinned store');
        this._watchFolders(settings.get('pinned-apps'));
    }
    items(includeMissing = false) {
        const out = [];
        for (const entry of this._snapshot().top) {
            if (ops.isFolderEntry(entry)) {
                // A hand-edited / imported id that cannot be a dconf path element has no folder settings.
                if (!isValidFolderId(entry.id))
                    continue;
                out.push({ kind: 'folder', uuid: entry.id, name: entry.name || this._folderName(entry.id) });
            }
            else if (isAppEntry(entry)) {
                const missing = !this._exists(entry.id);
                if (missing && !includeMissing)
                    continue;
                out.push(missing ? { kind: 'app', id: entry.id, missing: true } : { kind: 'app', id: entry.id });
            }
            else {
                out.push({ kind: 'custom', entry });
            }
        }
        return out;
    }
    folderApps(uuid, includeMissing = false) {
        const snap = this._snapshot();
        if (!isValidFolderId(uuid) || !snap.top.some(e => ops.isFolderEntry(e) && e.id === uuid))
            return [];
        const list = snap.folders[uuid] ?? [];
        return includeMissing ? [...list] : list.filter(e => !isAppEntry(e) || this._exists(e.id));
    }
    isPinned(id) {
        return ops.isPinnedIn(this._snapshot(), id);
    }
    /** The folder `id` is pinned in (null when it is at the top level or not pinned). */
    folderOf(id) {
        const snap = this._snapshot();
        if (snap.top.some(e => e.id === id))
            return null;
        return Object.keys(snap.folders).find(uuid => snap.folders[uuid].some(e => e.id === id)) ?? null;
    }
    pin(id, index) {
        this._apply(s => ops.pin(s, id, this._rawIndex(s, index)));
    }
    unpin(id) {
        this._apply(s => ops.unpin(s, id));
    }
    move(fromIndex, toIndex) {
        this._apply(s => {
            const visible = this._visibleRaw(s);
            const from = visible[fromIndex];
            if (from === undefined)
                return s;
            return ops.move(s, from, ops.visibleToRawMove(visible, s.top.length, toIndex));
        });
    }
    moveShown(fromIndex, toIndex) {
        this._apply(s => {
            const shown = this._displayedRaw(s);
            const from = shown[fromIndex];
            if (from === undefined)
                return s;
            const dest = shown[Math.max(0, Math.min(toIndex, shown.length - 1))];
            let next = ops.move(s, from, dest);
            if (next === s)
                return s;
            // The moved entry now sits at `dest`. A repeat of it that it was moved past would become its
            // first occurrence (the one the menu shows) and the row would land short: park such repeats
            // right behind it.
            const key = this._shownKey(s.top[from]);
            const firstOf = (list) => list.findIndex(e => this._shownKey(e) === key);
            for (let pos = dest, first = firstOf(next.top); first >= 0 && first < pos; first = firstOf(next.top)) {
                next = ops.move(next, first, pos);
                pos--;
            }
            return next;
        });
    }
    moveInFolder(uuid, fromIndex, toIndex) {
        this._apply(s => ops.moveInFolder(s, uuid, fromIndex, toIndex));
    }
    createFolder(name, ids, index) {
        const uuid = this._newUuid();
        this._apply(s => ops.createFolder(s, uuid, name, ids, this._rawIndex(s, index)));
        return uuid;
    }
    renameFolder(uuid, name) {
        this._apply(s => ops.renameFolder(s, uuid, name));
    }
    deleteFolder(uuid) {
        this._apply(s => ops.deleteFolder(s, uuid));
    }
    dissolveFolder(uuid) {
        this._apply(s => ops.dissolveFolder(s, uuid));
    }
    /** Everything an undo of pin / unpin / remove-from-folder has to put back; `name` is for the caller's banner. */
    captureState(name) {
        const folders = ops.folderUuids(this._snapshot().top).filter(isValidFolderId);
        return { uuid: '', name, snapshot: this._settings.snapshot(['pinned-apps'], folders), after: null };
    }
    captureFolder(uuid) {
        const entry = this._snapshot().top.find(e => ops.isFolderEntry(e) && e.id === uuid);
        if (!entry || !isValidFolderId(uuid))
            return null;
        return { uuid, name: entry.name || this._folderName(uuid), snapshot: this._settings.snapshot(['pinned-apps'], [uuid]), after: null };
    }
    markDissolved(undo) {
        undo.after = this._stateKey(undo);
    }
    isUnchangedSince(undo) {
        return undo.after === null || undo.after === this._stateKey(undo);
    }
    restoreFolder(undo) {
        if (!this.isUnchangedSince(undo))
            return false;
        // A drop that made a folder wrote its keys; the snapshot predates it, so restore alone would orphan them.
        const before = ops.folderUuids(this._snapshot().top).filter(isValidFolderId);
        this._writing++;
        try {
            this._settings.restore(undo.snapshot);
            this._cache = null;
            const kept = new Set(ops.folderUuids(this._snapshot().top)); // also re-watches the remaining folders
            for (const uuid of before) {
                if (kept.has(uuid) || undo.snapshot.folders.has(uuid))
                    continue;
                this._unwatch(uuid);
                this._settings.deleteFolder(uuid);
            }
        }
        finally {
            this._writing--;
        }
        this._emit();
        return true;
    }
    invalidate() {
        this._existsCache.clear();
    }
    addToFolder(uuid, id, index) {
        this._apply(s => ops.addToFolder(s, uuid, id, index));
    }
    removeFromFolder(uuid, id, toIndex) {
        this._apply(s => ops.removeFromFolder(s, uuid, id, this._rawIndex(s, toIndex)));
    }
    onChanged(scope, cb) {
        this._listeners.add(cb);
        scope.add(() => this._listeners.delete(cb), 'pinned listener');
    }
    // -- internals -----------------------------------------------------------------------
    /** Parsing a .desktop file per entry on every sync / drop is wasteful: remember the answer. */
    _desktopFileExists(id) {
        let v = this._existsCache.get(id);
        if (v === undefined) {
            v = GioUnix.DesktopAppInfo.new(id) !== null;
            this._existsCache.set(id, v);
        }
        return v;
    }
    /** The pinned list plus the lists of the folders the undo remembers (a folder app removed behind its back counts). */
    _stateKey(undo) {
        // A folder the undo remembers may no longer be in the pinned list, so its lists are read directly; a folder
        // the change created is in the list now and counts too (a later addition to it must end the undo window).
        const top = this._snapshot().top;
        const ids = new Set([...undo.snapshot.folders.keys(), ...ops.folderUuids(top).filter(isValidFolderId)]);
        const folders = [...ids].map(id => [id, (this._folders.get(id)?.folder ?? this._settings.folder(id)).pinnedApps]);
        return JSON.stringify([top, folders]);
    }
    /** Full-list indices of the entries items(true) shows (all but folder entries with an unusable id). */
    _shownRaw(s) {
        const out = [];
        s.top.forEach((e, i) => {
            if (!ops.isFolderEntry(e) || isValidFolderId(e.id))
                out.push(i);
        });
        return out;
    }
    /**
     * Raw indices of what the menu shows, in order: _shownRaw without repeats. The menu draws one tile per
     * distinct entry (a hand-edited pinned-apps may list an id twice), so its tile index is an index here,
     * not into _shownRaw.
     */
    _displayedRaw(s) {
        const seen = new Set();
        return this._shownRaw(s).filter(i => {
            const key = this._shownKey(s.top[i]);
            if (seen.has(key))
                return false;
            seen.add(key);
            return true;
        });
    }
    /** Identity of a top-level entry as the menu keys its tiles: kind plus id. */
    _shownKey(e) {
        return `${ops.isFolderEntry(e) ? 'f' : isAppEntry(e) ? 'a' : 'c'}:${e.id}`;
    }
    _emit() {
        for (const cb of [...this._listeners])
            cb();
    }
    _folderName(uuid) {
        try {
            return this._watch(uuid).folder.name;
        }
        catch {
            return '';
        }
    }
    /** Cached FolderSettings with its 'changed' connection owned by a per-folder scope. */
    _watch(uuid) {
        let w = this._folders.get(uuid);
        if (w)
            return w;
        const folder = this._settings.folder(uuid);
        const child = new Scope(`pinned/${uuid}`);
        const release = this._scope.add(() => child.dispose(), `folder ${uuid}`);
        folder.onChanged(child, () => {
            this._cache = null;
            if (this._writing === 0)
                this._externalEmit.call();
        });
        w = { folder, release };
        this._folders.set(uuid, w);
        return w;
    }
    _unwatch(uuid) {
        this._folders.get(uuid)?.release();
        this._folders.delete(uuid);
    }
    /** Keep exactly one watcher per folder entry in `top`. */
    _watchFolders(top) {
        const wanted = new Set(ops.folderUuids(top).filter(isValidFolderId));
        for (const uuid of [...this._folders.keys()]) {
            if (!wanted.has(uuid))
                this._unwatch(uuid);
        }
        for (const uuid of wanted)
            this._watch(uuid);
    }
    /** The pinned list and folder lists, unpacked and sanitised once until one of them changes (ops never edits it in place). */
    _snapshot() {
        if (this._cache)
            return this._cache;
        const top = this._settings.get('pinned-apps');
        this._watchFolders(top);
        const folders = {};
        for (const uuid of ops.folderUuids(top).filter(isValidFolderId))
            folders[uuid] = this._watch(uuid).folder.pinnedApps;
        this._cache = { top, folders };
        return this._cache;
    }
    /** Full-list indices of the entries the UI sees (missing apps left out). */
    _visibleRaw(s) {
        const out = [];
        s.top.forEach((e, i) => {
            if (ops.isFolderEntry(e) ? !isValidFolderId(e.id) : isAppEntry(e) && !this._exists(e.id))
                return; // not in items(): same filter, or the UI's indices drift
            out.push(i);
        });
        return out;
    }
    _rawIndex(s, visibleIndex) {
        if (visibleIndex === undefined)
            return undefined;
        return ops.visibleToRaw(this._visibleRaw(s), s.top.length, visibleIndex);
    }
    _apply(op) {
        const prev = this._snapshot();
        const next = op(prev);
        if (next === prev)
            return;
        let changed = false;
        this._writing++;
        try {
            const nameOf = (s, uuid) => s.top.find(e => e.id === uuid)?.name ?? '';
            // Folder contents first, so anything that sees the new top list finds them.
            for (const [uuid, list] of Object.entries(next.folders)) {
                const old = prev.folders[uuid];
                const folder = this._watch(uuid).folder;
                if (!old || !sameEntries(old, list)) {
                    folder.pinnedApps = [...list];
                    changed = true;
                }
                if (!old || nameOf(prev, uuid) !== nameOf(next, uuid)) {
                    folder.name = nameOf(next, uuid);
                    changed = true;
                }
            }
            if (!sameEntries(prev.top, next.top)) {
                this._settings.set('pinned-apps', [...next.top]);
                changed = true;
            }
            for (const uuid of Object.keys(prev.folders)) {
                if (uuid in next.folders)
                    continue;
                this._unwatch(uuid);
                this._settings.deleteFolder(uuid);
                changed = true;
            }
            this._cache = null;
            this._watchFolders(next.top);
        }
        finally {
            this._writing--;
        }
        if (changed)
            this._emit();
    }
}
