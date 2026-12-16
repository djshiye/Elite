// SPDX-License-Identifier: Apache-2.0
//
// Pure helpers that turn audio streams into the per-app rows the popup shows.
// No GNOME imports here, so the unit tests can run this file on its own.

export const MAX_VOLUME = 1.5;

export function clampVolume(volume) {
    return Number.isFinite(volume) ? Math.min(Math.max(volume, 0), MAX_VOLUME) : 0;
}

/**
 * @typedef {object} StreamInfo
 * @property {number} id
 * @property {string} appKey  what groups streams into one app
 * @property {string} appId   desktop-file id without ".desktop"; may be empty
 * @property {string} appName
 * @property {string} iconName
 * @property {string} title
 * @property {number} volume  0 – 1.5, 1 = 100 %
 * @property {boolean} muted
 * @property {boolean} active
 */

/**
 * @typedef {object} AppInfo
 * @property {string} key
 * @property {string} appId
 * @property {string} appName
 * @property {string} iconName
 * @property {string[]} titles     distinct titles of what is playing
 * @property {number} volume       the loudest stream's volume
 * @property {boolean} muted       true when every stream is muted
 * @property {boolean} active      true when any stream is playing
 * @property {number[]} streamIds
 */

/**
 * One entry per app, in a stable order. A browser with five tabs playing is
 * one app, not five rows.
 *
 * @param {StreamInfo[]} streams
 * @returns {AppInfo[]}
 */
export function groupStreams(streams) {
    const groups = new Map();
    for (const stream of [...streams].sort((a, b) => a.id - b.id)) {
        const members = groups.get(stream.appKey);
        if (members)
            members.push(stream);
        else
            groups.set(stream.appKey, [stream]);
    }

    return [...groups].map(([key, members]) => {
        const playing = members.filter(stream => stream.active);
        // Describe the app by what is playing; fall back to everything.
        const shown = playing.length > 0 ? playing : members;
        const pick = field =>
            shown.find(stream => stream[field])?.[field] ??
            members.find(stream => stream[field])?.[field] ?? '';

        return {
            key,
            appId: pick('appId'),
            appName: pick('appName'),
            iconName: pick('iconName'),
            titles: [...new Set(shown.map(stream => stream.title).filter(Boolean))],
            volume: Math.max(...members.map(stream => stream.volume)),
            muted: members.every(stream => stream.muted),
            active: playing.length > 0,
            streamIds: members.map(stream => stream.id),
        };
    });
}

/**
 * Remembers the last level of every stream and answers per app.
 *
 * The engine only reports a stream while its level changes (a silent stream is
 * sent once with 0 and then left out), so the last value has to be kept.
 */
export class LevelTracker {
    constructor() {
        this._peaks = new Map();
    }

    /**
     * @param {Array<[number, number]>} pairs stream id and peak, 0 – 1
     * @returns {Set<number>} the ids that were in `pairs`
     */
    update(pairs) {
        const seen = new Set();
        for (const [id, peak] of pairs) {
            if (!Number.isInteger(id) || !Number.isFinite(peak))
                continue;
            this._peaks.set(id, Math.min(Math.max(peak, 0), 1));
            seen.add(id);
        }
        return seen;
    }

    /** The loudest of the given streams. */
    peakOf(streamIds) {
        let peak = 0;
        for (const id of streamIds)
            peak = Math.max(peak, this._peaks.get(id) ?? 0);
        return peak;
    }

    /** Forgets every stream that is not in `streamIds`. */
    keepOnly(streamIds) {
        const keep = new Set(streamIds);
        for (const id of [...this._peaks.keys()]) {
            if (!keep.has(id))
                this._peaks.delete(id);
        }
    }

    clear() {
        this._peaks.clear();
    }
}
