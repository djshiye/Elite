// SPDX-License-Identifier: GPL-2.0-or-later
// Work on files, all of it in the background. Nothing is ever overwritten, and nothing a person deletes is gone
// for good: it goes to the trash.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as journal from './journal.js';
import {numbered} from './names.js';

Gio._promisify(Gio.File.prototype, 'copy_async', 'copy_finish');
Gio._promisify(Gio.File.prototype, 'move_async', 'move_finish');
Gio._promisify(Gio.File.prototype, 'trash_async');
Gio._promisify(Gio.File.prototype, 'delete_async');
Gio._promisify(Gio.File.prototype, 'make_directory_async');
Gio._promisify(Gio.File.prototype, 'set_display_name_async');
Gio._promisify(Gio.File.prototype, 'query_info_async');
Gio._promisify(Gio.File.prototype, 'enumerate_children_async');
Gio._promisify(Gio.FileEnumerator.prototype, 'next_files_async');

const PRIORITY = GLib.PRIORITY_DEFAULT;
const NOFOLLOW = Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS;
const KEEP = Gio.FileCopyFlags.NOFOLLOW_SYMLINKS;

const INSIDE = 'A folder can’t be put inside itself.';

const isError = (e, code) => e instanceof GLib.Error && e.matches(Gio.IOErrorEnum, code);

/** The reason of an error, without the paths GLib puts in front. */
export const reason = e => e.message.replace(/^.*: /, '');

export async function children(folder, attributes) {
    const list = await folder.enumerate_children_async(attributes, Gio.FileQueryInfoFlags.NONE, PRIORITY, null);
    const all = [];
    for (;;) {
        const some = await list.next_files_async(64, PRIORITY, null);
        if (!some.length)
            return all;
        all.push(...some);
    }
}

const infoOf = (file, attributes) => file.query_info_async(attributes, NOFOLLOW, PRIORITY, null);

async function isThere(file) {
    try {
        await infoOf(file, 'standard::type');
        return true;
    } catch (e) {
        if (isError(e, Gio.IOErrorEnum.NOT_FOUND))
            return false;
        throw e;
    }
}

/** Runs `attempt(target, name)` with one name after the other until none is in the way. */
async function freshName(folder, name, isFolder, attempt, onName) {
    for (let n = 1; ; n++) {
        const next = numbered(name, n, isFolder);
        const target = folder.get_child(next);
        // Asked first, so that `onName` doesn't hear of a name that is taken.
        if (await isThere(target))
            continue;
        onName?.(next);
        try {
            await attempt(target);
            return next;
        } catch (e) {
            if (!isError(e, Gio.IOErrorEnum.EXISTS))
                throw e;
        }
    }
}

// What tells whether a file was changed: its kind, its size, when it was written and touched, and which one it is.
const MARKS = ['standard::type', 'standard::size', 'time::modified', 'time::modified-usec', 'time::changed',
    'time::changed-usec', 'unix::inode'];
const marksOf = info => MARKS.map(key => info.get_attribute_as_string(key)).join();
const isFolderInfo = info => info.get_file_type() === Gio.FileType.DIRECTORY;

const idOf = async file => (await infoOf(file, 'id::file')).get_attribute_string('id::file');

/** Copies `source` to `target`, which isn't there yet. Returns what was copied, for removeMoved(). */
async function copyTree(source, target, ownId) {
    const info = await infoOf(source, [...MARKS, 'unix::mode', 'id::file'].join());
    const copied = {file: source, marks: marksOf(info), children: null};
    if (!isFolderInfo(info)) {
        await source.copy_async(target, KEEP, PRIORITY, null, null);
        return copied;
    }
    // Links and mounts can lead back into where the copy is being made.
    if (info.get_attribute_string('id::file') === ownId)
        throw new Error(INSIDE);
    await target.make_directory_async(PRIORITY, null);
    copied.children = [];
    const list = await source.enumerate_children_async('standard::name', NOFOLLOW, PRIORITY, null);
    for (;;) {
        const some = await list.next_files_async(64, PRIORITY, null);
        if (!some.length)
            break;
        for (const child of some)
            copied.children.push(await copyTree(source.get_child(child.get_name()), target.get_child(child.get_name()), ownId));
    }
    // A private folder stays private. Some drives don't know modes.
    await setMode(target, info.get_attribute_uint32('unix::mode') & 0o7777 | 0o700).catch(() => {});
    return copied;
}

async function isUnchanged({file, marks, children: inside}) {
    if (marksOf(await infoOf(file, MARKS.join())) !== marks)
        return false;
    for (const child of inside ?? []) {
        if (!await isUnchanged(child))
            return false;
    }
    return true;
}

// Only for the original of a move between drives, once all of it has arrived, and only what was copied: a file that
// came or changed in the meantime stays, and so do the folders it is in, as only empty ones can be deleted.
async function removeMoved({file, marks, children: inside}) {
    for (const child of inside ?? [])
        await removeMoved(child);
    if (!inside && marksOf(await infoOf(file, MARKS.join())) !== marks)
        throw new Error('It was changed.');
    await file.delete_async(PRIORITY, null);
}

/** Deletes a folder that this program has made for itself, with what it put there. */
async function clear(folder) {
    const list = await folder.enumerate_children_async('standard::name,standard::type', NOFOLLOW, PRIORITY, null);
    for (;;) {
        const some = await list.next_files_async(64, PRIORITY, null);
        if (!some.length)
            break;
        for (const info of some) {
            const child = folder.get_child(info.get_name());
            await (isFolderInfo(info) ? clear(child) : child.delete_async(PRIORITY, null));
        }
    }
    await folder.delete_async(PRIORITY, null);
}

/**
 * Gives `source` the name `target` on the same drive, and never overwrites. GIO looks whether the name is free and
 * renames after that, so something that comes in between would be lost. Here the name is taken first, by something empty.
 */
async function giveName(source, target, isFolder) {
    const from = source.get_path(), to = target.get_path();
    if (from && to) {
        if (isFolder)
            target.make_directory(null);
        else
            target.create(Gio.FileCreateFlags.NONE, null).close(null);
        if (GLib.rename(from, to) === 0)
            return;
        target.delete(null);
    }
    // Another drive, or not allowed: this says which.
    await source.move_async(target, KEEP | Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE, PRIORITY, null, null);
}

/**
 * Copies `source` into `folder` under a name that is free. It is put together out of sight and gets its name once it
 * is complete, so when it fails nothing is left of it. Returns what was copied.
 */
async function copyInto(source, folder, name, isFolder, onName) {
    const {workshop, done} = journal.begin(folder);
    await workshop.make_directory_async(PRIORITY, null);
    try {
        await setMode(workshop, 0o700).catch(() => {});
        const made = workshop.get_child('copy');
        const copied = await copyTree(source, made, await idOf(workshop));
        await freshName(folder, name, isFolder, target => giveName(made, target, isFolder), onName);
        return copied;
    } finally {
        await clear(workshop).then(done, e => console.warn(`Desktop icons: a half copy could not be cleared away: ${e.code}`));
    }
}

/** Clears away the half copies of an earlier run that was cut off. What they were copies of is still where it was. */
export async function clearLeftovers() {
    for (const {workshop, done} of journal.leftovers()) {
        try {
            await clear(workshop);
            done();
        } catch (e) {
            // Its drive may not be there now, so it is tried again another time. If only the copy is gone, that is that.
            if (isError(e, Gio.IOErrorEnum.NOT_FOUND) && workshop.get_parent().query_exists(null))
                done();
        }
    }
}

/** Returns a sentence if the original is still there, or ''. */
async function moveInto(source, folder, name, isFolder, onName) {
    try {
        await freshName(folder, name, isFolder, target => giveName(source, target, isFolder), onName);
        return '';
    } catch (e) {
        if (!isError(e, Gio.IOErrorEnum.NOT_SUPPORTED) && !isError(e, Gio.IOErrorEnum.WOULD_RECURSE))
            throw e;
    }
    const copied = await copyInto(source, folder, name, isFolder, onName);
    try {
        if (!await isUnchanged(copied))
            return `“${name}” was changed while it was copied, so the original was kept too.`;
        await removeMoved(copied);
        return '';
    } catch (e) {
        return `“${name}” was copied, but not all of the original could be removed: ${reason(e)}`;
    }
}

/** Where a file really is, with every link on the way followed. */
async function realPlace(file) {
    const path = file.get_path();
    if (!path)
        return file;        // not on this computer
    const root = Gio.File.new_for_path('/');
    const rest = path.split('/');
    let place = root;
    // As many links as Linux itself follows.
    for (let links = 0; rest.length && links <= 40;) {
        const name = rest.shift();
        if (name === '..')
            place = place.get_parent() ?? root;
        if (['', '.', '..'].includes(name))
            continue;
        const next = place.get_child(name);
        const info = await infoOf(next, 'standard::is-symlink,standard::symlink-target');
        if (!info.get_is_symlink()) {
            place = next;
            continue;
        }
        const to = info.get_attribute_byte_string('standard::symlink-target');
        if (to.startsWith('/'))
            place = root;
        rest.unshift(...to.split('/'));
        links++;
    }
    if (rest.length)
        throw new Error('There are too many links in the way.');
    return place;
}

async function driveOf(file) {
    try {
        return (await infoOf(file, 'id::filesystem')).get_attribute_string('id::filesystem');
    } catch {
        return null;
    }
}

export async function isSameDrive(a, b) {
    const drive = await driveOf(a);
    return drive !== null && drive === await driveOf(b);
}

/**
 * Copies or moves `files` into `folder`. `onName(source, name)` hears the name each one is about to get.
 * Returns what went wrong, one sentence each.
 */
export async function transfer(files, folder, isMove, onName) {
    const problems = [];
    for (const source of files) {
        const name = source.get_basename();
        try {
            const place = await realPlace(folder);
            const parent = source.get_parent();
            // Not where a link leads to: the link itself is what is copied or moved.
            const from = parent ? (await realPlace(parent)).get_child(name) : source;
            if (place.equal(from) || place.has_prefix(from))
                throw new Error(INSIDE);
            if (isMove && place.equal(from.get_parent()))
                continue;
            const isFolder = isFolderInfo(await infoOf(source, 'standard::type'));
            const heard = next => onName?.(source, next);
            if (isMove) {
                const problem = await moveInto(source, folder, name, isFolder, heard);
                if (problem)
                    problems.push(problem);
            } else {
                await copyInto(source, folder, name, isFolder, heard);
            }
        } catch (e) {
            problems.push(`Couldn’t ${isMove ? 'move' : 'copy'} “${name}”: ${reason(e)}`);
        }
    }
    return problems;
}

export async function trash(files) {
    const problems = [];
    for (const file of files) {
        try {
            await file.trash_async(PRIORITY, null);
        } catch (e) {
            problems.push(`Couldn’t move “${file.get_basename()}” to the trash: ${reason(e)}`);
        }
    }
    return problems;
}

export const rename = (file, name) => file.set_display_name_async(name, PRIORITY, null);

export const newFolder = (folder, name, onName) =>
    freshName(folder, name, true, target => target.make_directory_async(PRIORITY, null), onName);

function setAttributes(file, info) {
    return new Promise((resolve, reject) => {
        file.set_attributes_async(info, NOFOLLOW, PRIORITY, null, (_f, result) => {
            try {
                file.set_attributes_finish(result);
                resolve();
            } catch (e) {
                reject(e);
            }
        });
    });
}

/** Writes `metadata::` values. */
export function remember(file, values) {
    const info = new Gio.FileInfo();
    for (const [key, value] of Object.entries(values))
        info.set_attribute_string(`metadata::${key}`, value);
    return setAttributes(file, info);
}

export function setMode(file, mode) {
    const info = new Gio.FileInfo();
    info.set_attribute_uint32('unix::mode', mode);
    return setAttributes(file, info);
}
