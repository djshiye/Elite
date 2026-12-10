// One quiet note after an update: "Fedora Glass updated to 1.7.13".
//
// The watcher puts the user's look back by itself after an update, so nothing on screen
// says the update worked. When the Shell starts this extension at login and its version is
// newer than the one it last started with, GNOME shows one notification, once.
//
// - The version last started with is in ~/.cache/liquid-glass/extension-version.json
//   ({"version": "1.7.12"}). No file (a fresh install, or 1.7.12 and older): it is written,
//   nothing is shown.
// - Only at login: switched on later in a session (Apply in the app), it is only written.
// - Written before the note is shown: if it cannot be written, no note, so it can never
//   come again at every login.
// - Locked screen: waits until it is unlocked. Switched off before the note: nothing.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';

import {_} from './strings.js';

const FILE = 'extension-version.json';
const DELAY_S = 6;      // after login, once the desktop has settled

// Once per Shell: GNOME switches the extension off and on again at the first lock ("rebase").
let shown = false;
// Whether the Shell was still starting when this extension first started (set once).
let atLogin = null;

/** [1, 7, 12] from "1.7.12", or null. */
export function parseVersion(v) {
    if (typeof v !== 'string' || !/^\d+(\.\d+)*$/.test(v.trim()))
        return null;
    return v.trim().split('.').map(Number);
}

/** Whether version a is newer than b (both strings). False when either is not a version. */
export function newer(a, b) {
    const x = parseVersion(a), y = parseVersion(b);
    if (!x || !y)
        return false;
    for (let i = 0; i < Math.max(x.length, y.length); i++) {
        const d = (x[i] ?? 0) - (y[i] ?? 0);
        if (d)
            return d > 0;
    }
    return false;
}

function path() {
    return GLib.build_filenamev([GLib.get_user_cache_dir(), 'liquid-glass', FILE]);
}

function readSeen() {
    try {
        const [ok, bytes] = Gio.File.new_for_path(path()).load_contents(null);
        if (!ok)
            return null;
        const v = JSON.parse(new TextDecoder().decode(bytes))?.version;
        return typeof v === 'string' ? v : null;
    } catch {
        return null;     // none yet, or unreadable: as on a fresh install
    }
}

function writeSeen(version) {
    try {
        GLib.mkdir_with_parents(GLib.build_filenamev([GLib.get_user_cache_dir(), 'liquid-glass']), 0o700);
        const bytes = new TextEncoder().encode(`${JSON.stringify({version})}\n`);
        return GLib.file_set_contents_full(path(), bytes, GLib.FileSetContentsFlags.CONSISTENT, 0o600);
    } catch (e) {
        console.error(`Fedora Glass: can't note the version: ${e}`);
        return false;
    }
}

/** What there is to do now: 'note' (an update: show it), 'write' (only remember it), or null. */
export function decide(version, seen, login) {
    if (!parseVersion(version) || seen === version)
        return null;
    return login && seen !== null && newer(version, seen) ? 'note' : 'write';
}

function show(version, iconPath) {
    const title = _('Fedora Glass updated to {version}').replace('{version}', version);
    try {
        const icon = new Gio.FileIcon({file: Gio.File.new_for_path(iconPath)});
        const source = new MessageTray.Source({title: 'Fedora Glass', icon});
        Main.messageTray.add(source);
        source.addNotification(new MessageTray.Notification({source, title, gicon: icon}));
    } catch (e) {
        // An older or newer GNOME without this API: its plain system note instead.
        console.error(`Fedora Glass: update note: ${e}`);
        Main.notify?.(title, '');
    }
}

export class UpdateNote {
    /** version: this extension's version-name; iconPath: the glass icon in its folder. */
    constructor(version, iconPath) {
        this._version = version;
        this._icon = iconPath;
        this._timer = 0;
        atLogin ??= Main.layoutManager?._startingUp === true;
        if (shown)
            return;
        const what = decide(version, readSeen(), atLogin);
        if (what === 'write')
            writeSeen(version);
        else if (what === 'note')
            this._wait();
    }

    _wait() {
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, DELAY_S, () => {
            this._timer = 0;
            if (Main.sessionMode?.isLocked) {
                this._wait();
                return GLib.SOURCE_REMOVE;
            }
            // Read again: another Shell part may have noted it meanwhile.
            if (decide(this._version, readSeen(), true) === 'note' && writeSeen(this._version)) {
                shown = true;
                show(this._version, this._icon);
            }
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
    }
}

/** For tests: a new Shell. */
export function forget() {
    shown = false;
    atLogin = null;
}
