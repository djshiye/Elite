// Pure list manipulation for the pinned apps / folders model. No gi:// imports, so it is
// unit-tested with `gjs -m` (tests/pinned.test.js).
//
// The model is a snapshot:
//   top      the `pinned-apps` list. Folder entries are {id: <uuid>, name, isFolder: 'true'}
//   folders  uuid -> the folder's own `pinned-apps` list
// Every operation is a pure function: it returns a NEW snapshot (the input is never
// mutated) or the very same object when the operation is a no-op.
//
// Invariants kept by every operation:
//   * an app id appears at most once in the whole snapshot (top level or one folder)
//   * a folder that becomes empty through removal is deleted (top entry + folder list)
//   * a folder entry in `top` always has a list in `folders` (possibly empty only right
//     after createFolder with no ids)
//
// Index convention: every index argument refers to the list AS IT WAS BEFORE the
// operation. When the operation itself removes entries in front of the insertion point
// (moving an app out of the top level into a folder, an emptied folder disappearing, ...),
// the index is adjusted so the entry lands where the caller saw the slot. `move` is plain
// array move: remove at `from`, insert at `to` in the shortened array, so afterwards the
// entry sits at index `to`.
//
// normalizeSnapshot() repairs a snapshot from an untrusted place (a restored backup, a hand edit).
export function isFolderEntry(e) {
    return e.isFolder === 'true';
}
export function emptySnapshot() {
    return { top: [], folders: {} };
}
/** Is `id` an app/command/folder anywhere in the snapshot (folders included)? */
export function isPinnedIn(s, id) {
    if (s.top.some(e => e.id === id))
        return true;
    return Object.values(s.folders).some(list => list.some(e => e.id === id));
}
export function folderUuids(top) {
    return top.filter(isFolderEntry).map(e => e.id);
}
/**
 * Translate an index into a "visible" subset of `top` (e.g. without apps whose desktop
 * file is gone) into an index into the full list. `rawOfVisible[i]` is the full-list
 * index of the i-th visible entry. Beyond the end maps to `rawLength` (append).
 */
export function visibleToRaw(rawOfVisible, rawLength, visibleIndex) {
    if (visibleIndex === undefined)
        return undefined;
    if (visibleIndex < 0)
        return 0;
    return visibleIndex >= rawOfVisible.length ? rawLength : rawOfVisible[visibleIndex];
}
/** Like visibleToRaw but for the destination of a `move`: the entry takes the slot of the visible entry at `to`. */
export function visibleToRawMove(rawOfVisible, rawLength, visibleTo) {
    if (rawOfVisible.length === 0)
        return clamp(visibleTo, Math.max(0, rawLength - 1));
    return rawOfVisible[clamp(visibleTo, rawOfVisible.length - 1)];
}
function mutable(s) {
    const folders = {};
    for (const [uuid, list] of Object.entries(s.folders))
        folders[uuid] = [...list];
    return { top: [...s.top], folders };
}
function clamp(i, max) {
    return Math.max(0, Math.min(i, max));
}
function topIndexOfFolder(top, uuid) {
    return top.findIndex(e => isFolderEntry(e) && e.id === uuid);
}
/** Remove every top entry of the folder (a hand-edited list may list it twice) and its list. Returns the removed top indices, ascending. */
function dropFolder(m, uuid) {
    const removed = [];
    const kept = [];
    m.top.forEach((e, i) => {
        if (isFolderEntry(e) && e.id === uuid)
            removed.push(i);
        else
            kept.push(e);
    });
    m.top = kept;
    delete m.folders[uuid];
    return removed;
}
/**
 * Pull `ids` out of the top level and every folder. Folders emptied by that are deleted
 * (except `keepFolder`). Returns the extracted entries in the order of `ids` (ids that were
 * not pinned yield a fresh {id}).
 */
function extract(m, ids, keepFolder) {
    const out = [];
    for (const id of ids) {
        let found;
        // Every top-level match goes (a hand-edited list may hold the id twice); the first one is returned.
        for (let ti = 0; ti < m.top.length;) {
            if (isFolderEntry(m.top[ti]) || m.top[ti].id !== id) {
                ti++;
                continue;
            }
            const [e] = m.top.splice(ti, 1);
            found ??= e;
        }
        for (const [uuid, list] of Object.entries(m.folders)) {
            let hit = false;
            for (let fi = 0; fi < list.length;) {
                if (list[fi].id !== id) {
                    fi++;
                    continue;
                }
                const [e] = list.splice(fi, 1);
                found ??= e;
                hit = true;
            }
            if (hit && list.length === 0 && uuid !== keepFolder)
                dropFolder(m, uuid);
        }
        out.push(found ?? { id });
    }
    return out;
}
/** Indices of `before` entries that are no longer present (by identity) in `after`. */
function removedPositions(before, after) {
    const kept = new Set(after);
    const out = [];
    before.forEach((e, i) => {
        if (!kept.has(e))
            out.push(i);
    });
    return out;
}
function adjust(index, removed) {
    return index - removed.filter(p => p < index).length;
}
// -- operations --------------------------------------------------------------------------
/** Pin `id` at `index` (default: end). No-op when already pinned anywhere. */
export function pin(s, id, index) {
    if (!id || isPinnedIn(s, id))
        return s;
    const m = mutable(s);
    m.top.splice(clamp(index ?? m.top.length, m.top.length), 0, { id });
    return m;
}
/** Unpin `id` wherever it is. A folder uuid deletes that folder. Emptied folders are deleted. */
export function unpin(s, id) {
    if (topIndexOfFolder(s.top, id) >= 0)
        return deleteFolder(s, id);
    if (!isPinnedIn(s, id))
        return s;
    const m = mutable(s);
    extract(m, [id]);
    return m;
}
/** Reorder the top level: remove at `from`, insert at `to`. Out-of-range `from` is a no-op. */
export function move(s, from, to) {
    if (from < 0 || from >= s.top.length)
        return s;
    const dest = clamp(to, s.top.length - 1);
    if (dest === from)
        return s;
    const m = mutable(s);
    const [e] = m.top.splice(from, 1);
    m.top.splice(dest, 0, e);
    return m;
}
/**
 * New folder `uuid` holding `ids` (pulled out of the top level or other folders). The
 * folder entry goes to `index`, by default into the slot of the first id taken from the
 * top level (drop-app-on-app semantics), else the end. Unknown ids are added as plain apps.
 */
export function createFolder(s, uuid, name, ids, index) {
    if (!uuid || topIndexOfFolder(s.top, uuid) >= 0 || uuid in s.folders)
        return s;
    const uniq = [...new Set(ids)].filter(id => id && !folderUuids(s.top).includes(id));
    const m = mutable(s);
    const before = [...m.top];
    const firstTop = before.findIndex(e => !isFolderEntry(e) && uniq.includes(e.id));
    const moved = extract(m, uniq);
    const removed = removedPositions(before, m.top);
    const wanted = index ?? (firstTop >= 0 ? firstTop : before.length);
    const at = clamp(adjust(wanted, removed), m.top.length);
    m.top.splice(at, 0, { id: uuid, name, isFolder: 'true' });
    m.folders[uuid] = moved;
    return m;
}
export function renameFolder(s, uuid, name) {
    const i = topIndexOfFolder(s.top, uuid);
    if (i < 0 || s.top[i].name === name)
        return s;
    const m = mutable(s);
    m.top[i] = { ...m.top[i], name };
    return m;
}
/** Delete the folder; its apps are unpinned. */
export function deleteFolder(s, uuid) {
    if (topIndexOfFolder(s.top, uuid) < 0 && !(uuid in s.folders))
        return s;
    const m = mutable(s);
    dropFolder(m, uuid);
    return m;
}
/**
 * Dissolve the folder: its entries move to the top level, in folder order, into the slot the
 * folder occupied (the "Delete Folder" menu item: nothing gets unpinned). Entries that are
 * already pinned at the top level are not duplicated.
 */
export function dissolveFolder(s, uuid) {
    if (topIndexOfFolder(s.top, uuid) < 0 && !(uuid in s.folders))
        return s;
    const m = mutable(s);
    const contents = m.folders[uuid] ?? [];
    const removed = dropFolder(m, uuid);
    const at = removed.length ? removed[0] : m.top.length;
    const fresh = contents.filter(e => !m.top.some(t => t.id === e.id));
    m.top.splice(at, 0, ...fresh);
    return m;
}
/** Reorder inside folder `uuid`: remove at `from`, insert at `to` (same contract as `move`). Out-of-range `from` is a no-op. */
export function moveInFolder(s, uuid, from, to) {
    const list = s.folders[uuid];
    if (!list || from < 0 || from >= list.length)
        return s;
    const dest = clamp(to, list.length - 1);
    if (dest === from)
        return s;
    const m = mutable(s);
    const [e] = m.folders[uuid].splice(from, 1);
    m.folders[uuid].splice(dest, 0, e);
    return m;
}
/** Move `id` (from the top level, another folder, or unpinned) into folder `uuid` at `index` (default end). */
export function addToFolder(s, uuid, id, index) {
    if (!id || topIndexOfFolder(s.top, uuid) < 0 || !(uuid in s.folders) || topIndexOfFolder(s.top, id) >= 0)
        return s;
    const m = mutable(s);
    const list = m.folders[uuid];
    const own = list.findIndex(e => e.id === id);
    let at;
    if (own >= 0) {
        const wanted = index ?? list.length;
        const [e] = list.splice(own, 1);
        at = clamp(wanted - (own < wanted ? 1 : 0), list.length);
        list.splice(at, 0, e);
        return m;
    }
    const [e] = extract(m, [id], uuid);
    const target = m.folders[uuid];
    at = clamp(index ?? target.length, target.length);
    target.splice(at, 0, e);
    return m;
}
/**
 * Move `id` out of folder `uuid` to the top level at `toIndex` (default end). An emptied folder is deleted, and when
 * no `toIndex` is given its last app takes the folder's slot (it does not jump to the end of the list).
 */
export function removeFromFolder(s, uuid, id, toIndex) {
    const list = s.folders[uuid];
    if (!list || !list.some(e => e.id === id) || topIndexOfFolder(s.top, id) >= 0)
        return s;
    const m = mutable(s);
    const taken = m.folders[uuid].find(x => x.id === id);
    m.folders[uuid] = m.folders[uuid].filter(x => x.id !== id);
    // Damaged state: the app is pinned elsewhere too. Only take it out of this folder, never pin it twice.
    const elsewhere = m.top.some(e => !isFolderEntry(e) && e.id === id)
        || Object.entries(m.folders).some(([u, l]) => u !== uuid && l.some(e => e.id === id));
    let wanted = toIndex;
    if (m.folders[uuid].length === 0) {
        const removed = dropFolder(m, uuid);
        if (wanted === undefined)
            wanted = removed.length ? removed[0] : undefined;
        else
            wanted = adjust(wanted, removed);
    }
    if (!elsewhere)
        m.top.splice(clamp(wanted ?? m.top.length, m.top.length), 0, taken);
    return m;
}
/**
 * Restores the invariants on a snapshot read from an untrusted place (a backup, a hand edit): every folder uuid
 * once at the top level (first kept), every app id once in the whole snapshot (top level first, then the folders in
 * top-level order, first occurrence kept), no folder entries inside a folder. Folders not referenced from `top` are
 * dropped from `folders`. Returns `s` itself when nothing had to change.
 */
export function normalizeSnapshot(s) {
    const seenApps = new Set();
    const seenFolders = new Set();
    let changed = false;
    const top = s.top.filter(e => {
        const set = isFolderEntry(e) ? seenFolders : seenApps;
        if (set.has(e.id)) {
            changed = true;
            return false;
        }
        set.add(e.id);
        return true;
    });
    const folders = {};
    for (const uuid of folderUuids(top)) {
        folders[uuid] = (s.folders[uuid] ?? []).filter(e => {
            if (isFolderEntry(e) || seenApps.has(e.id)) {
                changed = true;
                return false;
            }
            seenApps.add(e.id);
            return true;
        });
    }
    if (Object.keys(s.folders).some(uuid => !(uuid in folders)))
        changed = true;
    return changed ? { top, folders } : s;
}
