// SPDX-License-Identifier: GPL-2.0-or-later
// File names: what is shown, how a clash gets a new name, what can't be a name. Free of GNOME imports.

export const isShownName = name => !name.startsWith('.') && !name.endsWith('~');

// Linux counts the bytes of a name, not its letters.
const LONGEST = 255;
const lengthOf = name => new TextEncoder().encode(name).length;

/** The length of the name without its ending: what renaming selects. Folders have no ending. */
export function stemLength(name, isFolder = false) {
    if (isFolder)
        return [...name].length;
    const ending = /(\.tar)?\.[^.\s]{1,10}$/.exec(name);
    return [...(ending && ending.index > 0 ? name.slice(0, ending.index) : name)].length;
}

/** `name`, or with a number if it is the n-th try: “name (2).txt”. */
export function numbered(name, n, isFolder = false) {
    if (n < 2)
        return name;
    const chars = [...name];
    const at = stemLength(name, isFolder);
    const stem = chars.slice(0, at), ending = ` (${n})${chars.slice(at).join('')}`;
    while (stem.length > 1 && lengthOf(stem.join('') + ending) > LONGEST)
        stem.pop();
    return stem.join('') + ending;
}

/** Why `name` can't be a file's name, in plain words, or '' if it can. `exists(name)` asks the folder. */
export function nameProblem(name, exists = () => false) {
    if (!name.trim())
        return 'Type a name.';
    if (name.includes('/'))
        return 'A name can’t contain “/”.';
    if (name === '.' || name === '..')
        return 'That name can’t be used.';
    if (lengthOf(name) > LONGEST)
        return 'That name is too long.';
    if (exists(name))
        return 'There is already something with that name.';
    return '';
}
