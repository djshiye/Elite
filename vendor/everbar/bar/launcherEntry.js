// SPDX-License-Identifier: GPL-2.0-or-later
// Reads what apps say about their badge (com.canonical.Unity.LauncherEntry.Update). Any program can send
// this, so nothing in it is trusted. No GNOME imports.

export const appIdOf = id => String(id).replace(/\.desktop$/, '');

/** The app a notification belongs to: Evolution sends its reminders and new mail from helpers with other names. */
export const ownerOf = id => (/^org\.gnome\.Evolution[-.]/.test(id) ? 'org.gnome.Evolution' : appIdOf(id));

/** [uri, {count, count-visible, progress, progress-visible, urgent}] -> {id, count, progress, urgent} or null. */
export function readUpdate(args) {
    const [uri, values] = Array.isArray(args) ? args : [];
    const match = /^application:\/\/([\w.+ -]{1,200})$/.exec(typeof uri === 'string' ? uri : '');
    if (!match || !values || typeof values !== 'object')
        return null;
    const out = {id: appIdOf(match[1])};
    const count = Number(values['count']);
    if ('count-visible' in values && !values['count-visible'])
        out.count = undefined;
    else if ('count' in values && Number.isFinite(count))
        out.count = Math.max(0, Math.floor(count));
    const progress = Number(values['progress']);
    if ('progress-visible' in values && !values['progress-visible'])
        out.progress = null;
    else if ('progress' in values && Number.isFinite(progress))
        out.progress = Math.max(0, Math.min(1, progress));
    if ('urgent' in values)
        out.urgent = values['urgent'] === true;
    return out;
}

export const badgeText = n => (n > 99 ? '99+' : String(n));
