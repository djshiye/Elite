// SPDX-License-Identifier: GPL-2.0-or-later
// The shapes of the marks under a running app. No GNOME imports.
//
// marks(style, o) returns [{at, length, across, thick, round, shade}] on a line of o.length:
//   at/length   along the edge the marks sit on
//   thick       how thick it is
//   round       corner radius
//   shade       1 the colour itself, less for a part that stands back (METRO's stacked windows)
// o: {length, size, windows (1..4), focus 0..1 (how far the animation to "focused" is)}

const MAX = 4;
const lerp = (a, b, t) => a + (b - a) * t;

function row(o, size, gap, round) {
    const n = o.windows;
    const width = n * size + (n - 1) * gap;
    const start = (o.length - width) / 2;
    return Array.from({length: n}, (_, i) => ({at: start + i * (size + gap), length: size, thick: o.size, round, shade: 1}));
}

const STYLES = {
    // One pill: short and quiet, long for the focused app. Two windows and more: a dot beside it.
    PILL(o) {
        const long = lerp(o.size * 2, Math.min(o.length * 0.42, o.size * 6), o.focus);
        const dots = Math.min(o.windows, 3) - 1;
        const gap = Math.max(2, o.size * 0.8);
        const width = long + dots * (o.size + gap);
        const start = (o.length - width) / 2;
        const out = [{at: start, length: long, thick: o.size, round: o.size / 2, shade: 1}];
        for (let i = 0; i < dots; i++)
            out.push({at: start + long + gap + i * (o.size + gap), length: o.size, thick: o.size, round: o.size / 2, shade: 0.7});
        return out;
    },
    DOTS: o => row({...o, size: o.size}, o.size, Math.max(2, o.size * 0.9), o.size / 2),
    SQUARES: o => row(o, o.size, Math.max(2, o.size), 0),
    DASHES(o) {
        const gap = Math.max(2, o.size);
        const each = Math.min(o.length / MAX, (o.length - (o.windows - 1) * gap) / o.windows);
        return row(o, Math.max(o.size, each - gap / 2), gap, 0);
    },
    SEGMENTED(o) {
        const gap = Math.max(1, Math.round(o.length / 32));
        return row(o, (o.length - (o.windows - 1) * gap) / o.windows, gap, 0);
    },
    SOLID: o => [{at: 0, length: o.length, thick: o.size, round: 0, shade: 1}],
    // A line with one square cut off at the end for each other window.
    CILIORA(o) {
        const gap = o.size, extra = o.windows - 1;
        const long = Math.max(o.size, o.length - extra * (o.size + gap));
        const out = [{at: 0, length: long, thick: o.size, round: 0, shade: 1}];
        for (let i = 0; i < extra; i++)
            out.push({at: long + gap + i * (o.size + gap), length: o.size, thick: o.size, round: 0, shade: 1});
        return out;
    },
    // A line, and a darker end that stands for the windows behind.
    METRO(o) {
        const end = o.windows > 1 ? o.length / MAX : 0;
        const out = [{at: 0, length: o.length - end, thick: o.size, round: 0, shade: 1}];
        if (end)
            out.push({at: o.length - end, length: end, thick: o.size, round: 0, shade: 0.65});
        return out;
    },
};

export const MARK_STYLES = Object.keys(STYLES);

export function marks(style, o) {
    const windows = Math.max(0, Math.min(MAX, o.windows));
    if (!windows)
        return [];
    return (STYLES[style] ?? STYLES.DOTS)({...o, windows, focus: Math.max(0, Math.min(1, o.focus ?? 0))});
}

/** Styles that touch the edge of the button; the others keep a little distance. */
export const touchesEdge = style => ['SEGMENTED', 'SOLID', 'CILIORA', 'METRO', 'DASHES'].includes(style);
