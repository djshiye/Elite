// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME's clock text on the lines of a narrow bar. No GNOME imports.

/**
 * 'Fri 25 Dec  14:05' -> the ways to write it, the widest first, each an array of lines: all on one, date and
 * time below each other, then a word on each line, then the hours and minutes apart too.
 */
export function clockLayouts(text) {
    const words = part => part.split(/[\s\u2002-\u200a]+/u).filter(Boolean);
    // The time sits closer together than the rest: it has the colons.
    const all = words(text);
    const at = all.findIndex(w => /[:∶]/u.test(w));
    if (at === -1)
        return [[all.join(' ')], all];
    // 14:05 or 2:05 PM
    const end = /^[^\d\s]{1,4}$/u.test(all[at + 1] ?? '') && at + 2 === all.length ? at + 2 : at + 1;
    const date = all.slice(0, at), time = all.slice(at, end), rest = all.slice(end);
    const join = list => (list.length ? [list.join(' ')] : []);
    return [
        [all.join(' ')],
        [...join(date), ...join(time), ...join(rest)],
        [...date, ...time, ...rest],
        all.flatMap(w => w.split(/[:∶]+/u)).filter(Boolean),
    ];
}
