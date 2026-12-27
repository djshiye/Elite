// SPDX-License-Identifier: GPL-2.0-or-later
// Which buttons the taskbar shows, and in what order. No GNOME imports.

/**
 * favorites: [appId]           pinned apps, in order ([] when they are not shown here)
 * running:   [{id, windows: [windowId]}]  apps with windows this taskbar shows, oldest first
 * o: {showRunning, group, launchers}
 *    group      one button per app; otherwise one per window
 *    launchers  not grouped: pinned apps keep a launcher and their windows go with the other windows
 * order: [appId]               the order the person dragged running apps into
 *
 * Returns [{key, app, window|null, launcher, pinned}].
 */
export function taskList(favorites, running, o, order = []) {
    const byId = new Map(running.map(r => [r.id, r]));
    const out = [];
    const app = (id, pinned) => out.push({key: id, app: id, window: null, launcher: false, pinned});
    const windows = (id, pinned) => {
        for (const window of byId.get(id).windows)
            out.push({key: `${id}#${window}`, app: id, window, launcher: false, pinned});
    };

    const separate = !o.group && o.launchers;
    for (const id of favorites) {
        if (separate)
            out.push({key: `${id}!`, app: id, window: null, launcher: true, pinned: true});
        else if (!o.group && byId.get(id)?.windows.length)
            windows(id, true);
        else
            app(id, true);
    }
    if (!o.showRunning)
        return out;

    const rank = new Map(order.map((id, i) => [id, i]));
    const others = running.filter(r => r.windows.length && (separate || !favorites.includes(r.id)));
    const sorted = others.map((r, i) => ({r, i})).sort((a, b) => {
        const ra = rank.get(a.r.id), rb = rank.get(b.r.id);
        // Apps nobody moved come after the ones somebody did, in the order they started.
        return (ra ?? Infinity) - (rb ?? Infinity) || a.i - b.i;
    });
    for (const {r} of sorted) {
        if (o.group)
            app(r.id, false);
        else
            windows(r.id, false);
    }
    return out;
}

/**
 * What a drop at `index` (between the buttons, counted without the dragged one) means.
 * keys: the app ids of the other buttons in order; pinnedCount: how many of them, from the start, are pinned.
 * canPin: whether this app can be pinned at all.
 * Returns {pin: index} to pin (or move) at that place, or {order: [appId]} for a running app; with `unpin` when a
 * pinned app was put among the running ones.
 */
export function dropResult(appId, wasPinned, keys, pinnedCount, index, canPin = true) {
    if (canPin && (index < pinnedCount || wasPinned && index === pinnedCount))
        return {pin: index};
    const rest = [...new Set(keys.slice(pinnedCount))];
    const at = Math.max(0, Math.min(rest.length, index - pinnedCount));
    rest.splice(at, 0, appId);
    return wasPinned && canPin ? {order: rest, unpin: true} : {order: rest};
}

/** The next one round in `list` after `current`; the first when `current` isn't in it. */
export function cycle(list, current, step = 1) {
    if (!list.length)
        return undefined;
    const at = list.indexOf(current);
    if (at === -1)
        return step > 0 ? list[0] : list[list.length - 1];
    return list[(at + step + list.length) % list.length];
}
