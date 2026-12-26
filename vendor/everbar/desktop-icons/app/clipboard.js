// SPDX-License-Identifier: GPL-2.0-or-later
// Copy, cut and paste, the way Files does it: a list of files, and whether they were cut.
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const GNOME = 'x-special/gnome-copied-files';

export function copyFiles(clipboard, files, isCut) {
    const text = [isCut ? 'cut' : 'copy', ...files.map(f => f.get_uri())].join('\n');
    clipboard.set_content(Gdk.ContentProvider.new_union([
        Gdk.ContentProvider.new_for_bytes(GNOME, new TextEncoder().encode(text)),
        Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_array(files)),
    ]));
}

const readText = clipboard => new Promise((resolve, reject) => {
    clipboard.read_async([GNOME], GLib.PRIORITY_DEFAULT, null, (_c, result) => {
        try {
            const [stream] = clipboard.read_finish(result);
            const into = Gio.MemoryOutputStream.new_resizable();
            into.splice_async(stream, Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET,
                GLib.PRIORITY_DEFAULT, null, (_o, spliced) => {
                    try {
                        into.splice_finish(spliced);
                        resolve(new TextDecoder().decode(into.steal_as_bytes().toArray()));
                    } catch (e) {
                        reject(e);
                    }
                });
        } catch (e) {
            reject(e);
        }
    });
});

const readList = clipboard => new Promise((resolve, reject) => {
    clipboard.read_value_async(Gdk.FileList.$gtype, GLib.PRIORITY_DEFAULT, null, (_c, result) => {
        try {
            resolve(clipboard.read_value_finish(result).get_files());
        } catch (e) {
            reject(e);
        }
    });
});

export const hasFiles = clipboard => {
    const formats = clipboard.get_formats();
    return formats.contain_mime_type(GNOME) || formats.contain_mime_type('text/uri-list') ||
        formats.contain_gtype(Gdk.FileList.$gtype);
};

/** {files, isCut}; no files when there are none to paste. */
export async function pasteFiles(clipboard) {
    if (!hasFiles(clipboard))
        return {files: [], isCut: false};
    if (clipboard.get_formats().contain_mime_type(GNOME)) {
        const [verb, ...uris] = (await readText(clipboard)).split(/\r?\n/).filter(line => line);
        return {files: uris.map(uri => Gio.File.new_for_uri(uri)), isCut: verb === 'cut'};
    }
    return {files: await readList(clipboard), isCut: false};
}
