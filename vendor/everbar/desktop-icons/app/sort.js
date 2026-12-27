// SPDX-License-Identifier: GPL-2.0-or-later
// The order of icons. Free of GNOME imports.

const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});

const byName = (a, b) => collator.compare(a.label, b.label) || collator.compare(a.id, b.id);
const ORDERS = {
    name: byName,
    type: (a, b) => collator.compare(a.type, b.type) || byName(a, b),
    modified: (a, b) => b.modified - a.modified || byName(a, b),
};

/** Items are {id, label, type, modified, isFolder, rank}. A rank (Home, Trash) puts one before everything else. */
export function sortItems(items, by = 'name', foldersFirst = true) {
    const order = ORDERS[by] ?? byName;
    return [...items].sort((a, b) =>
        (a.rank ?? 9) - (b.rank ?? 9) ||
        (foldersFirst ? Number(b.isFolder) - Number(a.isFolder) : 0) ||
        order(a, b));
}
