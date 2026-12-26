// SPDX-License-Identifier: GPL-2.0-or-later
// Remembers where a copy is being put together, so that the next run can clear it away if this one is cut off: by a
// crash, or because the computer is turned off. There is one small file for each copy, until it is done.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const FOLDER = GLib.build_filenamev([GLib.get_user_state_dir(), 'everbar', 'copies']);
const ID = /^\d+-\d+-[0-9a-f-]{36}$/;

/** When a program started, in ticks since the computer did; '' if it doesn't run. A number alone may be used again. */
function startOf(pid) {
    try {
        const [, bytes] = GLib.file_get_contents(`/proc/${pid}/stat`);
        // The name in brackets may have spaces and brackets itself.
        const fields = new TextDecoder().decode(bytes).split(')').at(-1).trim().split(' ');
        // It has ended, and only its number is still taken.
        return ['Z', 'X'].includes(fields[0]) ? '' : fields[19];
    } catch {
        return '';
    }
}

const workshopIn = (folder, id) => folder.get_child(`.everbar-${id}`);

/** A new hidden folder's place in `folder`, written down. It isn't made yet. Call `done` once it is gone again. */
export function begin(folder) {
    const pid = new Gio.Credentials().get_unix_pid();
    const id = `${pid}-${startOf(pid)}-${GLib.uuid_string_random()}`;
    const note = GLib.build_filenamev([FOLDER, id]);
    GLib.mkdir_with_parents(FOLDER, 0o700);
    GLib.file_set_contents(note, folder.get_uri());
    return {workshop: workshopIn(folder, id), done: () => GLib.unlink(note)};
}

/** The same for each one whose program is gone. Only what begin() has named itself. */
export function leftovers() {
    const found = [];
    let folder;
    try {
        folder = GLib.Dir.open(FOLDER, 0);
    } catch {
        return found;       // nothing was ever copied
    }
    for (let id = folder.read_name(); id; id = folder.read_name()) {
        const [pid, start] = id.split('-');
        if (!ID.test(id) || startOf(pid) === start)
            continue;
        const note = GLib.build_filenamev([FOLDER, id]);
        const [, bytes] = GLib.file_get_contents(note);
        const uri = new TextDecoder().decode(bytes);
        if (uri)
            found.push({workshop: workshopIn(Gio.File.new_for_uri(uri), id), done: () => GLib.unlink(note)});
        else
            GLib.unlink(note);
    }
    return found;
}
