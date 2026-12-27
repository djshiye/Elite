// SPDX-License-Identifier: GPL-2.0-or-later
// What is on the desktop: the files of the Desktop folder, kept up to date, and Home and Trash if wanted.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {children, remember} from './files.js';
import {formatCell, parseCell} from './grid.js';
import {isShownName} from './names.js';

const POSITION = 'desktop-icons-position';
const RESCAN = 150;             // in milliseconds

const ATTRIBUTES = [
    'standard::name', 'standard::display-name', 'standard::type', 'standard::icon', 'standard::content-type',
    'standard::is-hidden', 'standard::is-symlink', 'time::modified', 'access::can-execute', 'unix::mode',
    'thumbnail::path', 'thumbnail::is-valid', 'metadata::trusted', `metadata::${POSITION}`,
].join();

/** A .desktop file's own name and icon. */
async function readLauncher(file) {
    try {
        const [bytes] = await new Promise((resolve, reject) => file.load_contents_async(null, (_f, result) => {
            try {
                const [, contents] = file.load_contents_finish(result);
                resolve([contents]);
            } catch (e) {
                reject(e);
            }
        }));
        const keys = new GLib.KeyFile();
        keys.load_from_bytes(new GLib.Bytes(bytes), GLib.KeyFileFlags.NONE);
        const read = key => {
            try {
                return keys.get_locale_string('Desktop Entry', key, null);
            } catch {
                return '';
            }
        };
        const icon = read('Icon');
        return {
            name: read('Name'),
            icon: !icon ? null : GLib.path_is_absolute(icon)
                ? new Gio.FileIcon({file: Gio.File.new_for_path(icon)}) : new Gio.ThemedIcon({name: icon}),
        };
    } catch {
        return null;            // not a launcher after all: shown as the file it is
    }
}

export class DesktopModel {
    /** `changed()` is called whenever `items` is new; `failed(text)` when the folder can't be read. */
    constructor(settings, changed, failed) {
        this._settings = settings;
        this._changed = changed;
        this._failed = failed;
        /** By id: a file's name, or ':home' and ':trash'. */
        this.items = new Map();
        this._positions = new Map();    // what is remembered, newer than what gvfs may say for a moment
        this._timer = 0;
        this._serial = 0;
        const path = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP);
        // Without a Desktop folder of its own, GNOME names the home folder, and that must not end up here.
        this.folder = path && path !== GLib.get_home_dir() ? Gio.File.new_for_path(path) : null;
    }

    start() {
        if (!this.folder) {
            this._failed('There is no Desktop folder set up.');
            this.rescan();
            return;
        }
        try {
            GLib.mkdir_with_parents(this.folder.get_path(), 0o755);
            this._monitor = this.folder.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
            this._monitor.connect('changed', (_m, file, other, event) => this._event(file, other, event));
        } catch (e) {
            console.error(`Desktop icons: the Desktop folder can’t be watched: ${e.code}`);
        }
        try {
            this._trashMonitor = Gio.File.new_for_uri('trash:///').monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._trashMonitor.connect('changed', () => this.queue());
        } catch {
            this._trashMonitor = null;
        }
        this.rescan();
    }

    _event(file, other, event) {
        // A file renamed by anything keeps its place.
        if (event === Gio.FileMonitorEvent.RENAMED && other)
            this.renamed(file.get_basename(), other.get_basename());
        this.queue();
    }

    renamed(from, to) {
        const position = this._positions.get(from);
        if (!position)
            return;
        this._positions.delete(from);
        this.setPosition(to, position);
    }

    queue() {
        this._timer ||= GLib.timeout_add(GLib.PRIORITY_DEFAULT, RESCAN, () => {
            this._timer = 0;
            this.rescan();
            return GLib.SOURCE_REMOVE;
        });
    }

    async rescan() {
        const serial = ++this._serial;
        const items = new Map();
        try {
            for (const item of await this._specials())
                items.set(item.id, item);
            if (this.folder) {
                const infos = await children(this.folder, ATTRIBUTES);
                const files = infos.filter(info => isShownName(info.get_name()) && !info.get_attribute_boolean('standard::is-hidden'));
                for (const item of await Promise.all(files.map(info => this._item(info))))
                    items.set(item.id, item);
            }
        } catch {
            if (serial === this._serial)
                this._failed('The Desktop folder can’t be read.');
        }
        if (serial !== this._serial)
            return;
        for (const id of this._positions.keys()) {
            if (!items.has(id))
                this._positions.delete(id);
        }
        this.items = items;
        this._changed();
    }

    async _item(info) {
        const id = info.get_name();
        const file = this.folder.get_child(id);
        const type = info.get_file_type();
        const isFolder = type === Gio.FileType.DIRECTORY;
        const contentType = info.get_content_type() ?? '';
        const isLauncher = !isFolder && (id.endsWith('.desktop') || contentType === 'application/x-desktop');
        // Only a real file of one's own can be started, never whatever a link happens to point at.
        const canTrust = isLauncher && !info.get_is_symlink() && type === Gio.FileType.REGULAR;
        const isTrusted = canTrust && info.get_attribute_boolean('access::can-execute') &&
            info.get_attribute_string('metadata::trusted') === 'true';
        // A launcher can call itself anything, so until it is allowed it goes by its file name.
        const launcher = isTrusted ? await readLauncher(file) : null;
        let thumbnail = null;
        if (info.get_attribute_boolean('thumbnail::is-valid'))
            thumbnail = info.get_attribute_byte_string('thumbnail::path');
        if (!this._positions.has(id)) {
            const position = parseCell(info.get_attribute_string(`metadata::${POSITION}`));
            if (position)
                this._positions.set(id, position);
        }
        return {
            id, file, isFolder, isLauncher, isLink: info.get_is_symlink(), contentType, thumbnail, canTrust, isTrusted,
            label: launcher?.name || info.get_display_name(),
            icon: launcher?.icon ?? info.get_icon(),
            type: isFolder ? '' : contentType,
            modified: info.get_attribute_uint64('time::modified'),
            mode: info.get_attribute_uint32('unix::mode'),
        };
    }

    async _specials() {
        const list = [];
        const add = async (id, key, rank, file, label, iconName) => {
            if (!this._settings.get_boolean(key))
                return;
            if (!this._positions.has(id) && this.folder) {
                try {
                    const info = await this.folder.query_info_async(`metadata::desktop-icons-${id.slice(1)}`,
                        Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT, null);
                    const position = parseCell(info.get_attribute_string(`metadata::desktop-icons-${id.slice(1)}`));
                    if (position)
                        this._positions.set(id, position);
                } catch {
                    // no memory of it: the first free cell
                }
            }
            list.push({
                id, file, label, rank, special: id.slice(1), isFolder: true, type: '', modified: 0,
                icon: new Gio.ThemedIcon({name: iconName}), contentType: 'inode/directory',
            });
        };
        await add(':home', 'show-home', 0, Gio.File.new_for_path(GLib.get_home_dir()), 'Home', 'user-home');
        let isFull = false;
        const trash = Gio.File.new_for_uri('trash:///');
        if (this._settings.get_boolean('show-trash')) {
            try {
                const info = await trash.query_info_async('trash::item-count', Gio.FileQueryInfoFlags.NONE,
                    GLib.PRIORITY_DEFAULT, null);
                isFull = info.get_attribute_uint32('trash::item-count') > 0;
            } catch {
                // shown as empty
            }
        }
        await add(':trash', 'show-trash', 1, trash, 'Trash', isFull ? 'user-trash-full' : 'user-trash');
        return list;
    }

    /** Ids mapped to remembered cells. */
    get positions() {
        return this._positions;
    }

    setPosition(id, cell) {
        this._positions.set(id, cell);
        if (!this.folder)
            return;
        const [file, key] = id.startsWith(':')
            ? [this.folder, `desktop-icons-${id.slice(1)}`] : [this.folder.get_child(id), POSITION];
        remember(file, {[key]: formatCell(cell)}).catch(e => {
            // A file that is gone again has nothing to remember.
            if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND))
                console.warn(`Desktop icons: a place could not be remembered: ${e.code}`);
        });
    }
}
