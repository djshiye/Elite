// SPDX-License-Identifier: GPL-2.0-or-later
// Regular expressions for rules. GLib's, and not JavaScript's: those stop by themselves when a pattern takes too long
// for a text, which would otherwise freeze the whole desktop. Any web page can choose a window's title.
import GLib from 'gi://GLib';

import {MAX_TEXT} from './rules.js';

const MAX_TITLE = 300;
const known = new Map();

function compile(pattern) {
    try {
        return pattern.length <= MAX_TEXT ? GLib.Regex.new(pattern, GLib.RegexCompileFlags.OPTIMIZE, 0) : null;
    } catch {
        return null;
    }
}

export const isPattern = text => compile(text) !== null;

/** Whether some part of `text` fits the pattern. A pattern that is wrong or too slow fits nothing. */
export function fits(pattern, text) {
    if (!known.has(pattern)) {
        if (known.size > 100)
            known.clear();
        known.set(pattern, compile(pattern));
    }
    try {
        return known.get(pattern)?.match(text.slice(0, MAX_TITLE), 0)[0] ?? false;
    } catch {
        return false;
    }
}
