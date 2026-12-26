// SPDX-License-Identifier: GPL-2.0-or-later
// Which extensions the menu lists, and in which order. No GNOME imports, so the tests run it on its own.

export const APPS = ['com.mattjakeman.ExtensionManager.desktop', 'org.gnome.Extensions.desktop'];
/** The value of `extension-appid` for the website, and its address. */
export const WEBSITE = 'website';
export const WEBSITE_URL = 'https://extensions.gnome.org/local/';

/** The button beside each extension: the values of `button-icon`. */
export const RowButton = {SETTINGS: 0, REMOVE: 1, HOMEPAGE: 2};

const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

/**
 * How well a name fits what was typed: 0 is best, -1 is not at all. It starts with it, a word in it does, it has
 * it somewhere, or it has the letters in that order.
 */
export function rank(typed, name) {
    const wanted = fold(typed.trim());
    const text = fold(name);
    const at = text.indexOf(wanted);
    if (at === 0)
        return 0;
    if (at > 0)
        return text.split(/[^\p{L}\p{N}]+/u).some(word => word.startsWith(wanted)) ? 1 : 2;
    let first = -1;
    let last = -1;
    for (const letter of wanted.replace(/\s+/g, '')) {
        last = text.indexOf(letter, last + 1);
        if (last < 0)
            return -1;
        if (first < 0)
            first = last;
    }
    return 3 + last - first;
}

/** What to list of `all` ([{uuid, name}]). `hidden` is a Set of uuids. */
export function listed(all, {hidden, withHidden, typed}) {
    return all
        .filter(entry => withHidden || !hidden.has(entry.uuid))
        .map(entry => ({entry, fit: rank(typed, entry.name)}))
        .filter(({fit}) => fit >= 0)
        .sort((a, b) => a.fit - b.fit || a.entry.name.localeCompare(b.entry.name) || a.entry.uuid.localeCompare(b.entry.uuid))
        .map(({entry}) => entry);
}

/** `hidden` (a list) with `uuid` added, or taken out if it was there. */
export function toggled(hidden, uuid) {
    return hidden.includes(uuid) ? hidden.filter(id => id !== uuid) : [...hidden, uuid];
}

/** An extension names its homepage itself: only an address on the web is ever opened. */
export function webAddress(url) {
    return typeof url === 'string' && /^https?:\/\/[^\s/]\S*$/i.test(url) ? url : '';
}

/** The app for managing extensions that `wanted` stands for; '' for the website. */
export function managerApp(wanted, isInstalled) {
    if (wanted === WEBSITE)
        return '';
    return [wanted, ...APPS].find(id => id && isInstalled(id)) ?? '';
}
