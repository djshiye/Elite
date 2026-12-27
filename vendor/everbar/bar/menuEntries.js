// SPDX-License-Identifier: GPL-2.0-or-later
// No GNOME imports.
import {parseMenuEntries} from '../shared/model.js';

/** Dash to Panel had a second, older list of menu items as two lists. The new JSON, or null when there is none. */
export function mergeMenuEntries(text, titles, commands) {
    const extra = titles.length === commands.length
        ? titles.map((title, i) => ({title, cmd: commands[i]})).filter(e => e.title && e.cmd) : [];
    return extra.length ? JSON.stringify([...parseMenuEntries(text), ...extra]) : null;
}
