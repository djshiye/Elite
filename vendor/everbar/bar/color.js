// SPDX-License-Identifier: GPL-2.0-or-later
// Colours as {r, g, b (0..255), a (0..1)}. No GNOME imports.

const clamp = (v, high) => Math.max(0, Math.min(high, v));

/** Reads '#rgb', '#rrggbb', '#rrggbbaa', 'rgb(...)' and 'rgba(...)'; null for anything else. */
export function parse(text) {
    const s = String(text ?? '').trim();
    let m = /^#([0-9a-f]{3,8})$/i.exec(s);
    if (m) {
        let hex = m[1];
        if (hex.length === 3 || hex.length === 4)
            hex = [...hex].map(c => c + c).join('');
        if (hex.length !== 6 && hex.length !== 8)
            return null;
        const [r, g, b, a = 255] = hex.match(/../g).map(h => parseInt(h, 16));
        return {r, g, b, a: a / 255};
    }
    m = /^rgba?\(([^)]*)\)$/i.exec(s);
    if (!m)
        return null;
    const parts = m[1].split(',').map(p => Number.parseFloat(p));
    if (parts.length < 3 || parts.length > 4 || parts.some(p => !Number.isFinite(p)))
        return null;
    const [r, g, b, a = 1] = parts;
    return {r: clamp(Math.round(r), 255), g: clamp(Math.round(g), 255), b: clamp(Math.round(b), 255), a: clamp(a, 1)};
}

export const css = c => `rgba(${c.r},${c.g},${c.b},${Number(c.a.toFixed(3))})`;
export const withAlpha = (c, a) => ({...c, a: clamp(a, 1)});

/** `text` as CSS, or '' when it isn't a colour (so a bad value never reaches a style). */
export function safe(text) {
    const c = parse(text);
    return c ? css(c) : '';
}

/** 0 (black) to 1 (white), as the eye sees it. */
export const brightness = c => (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) / 255;

/** The strongest colour of an icon: pixels as bytes, `channels` per pixel, `stride` bytes per row. */
export function dominant(pixels, width, height, channels, stride) {
    const buckets = Array.from({length: 24}, () => ({w: 0, r: 0, g: 0, b: 0}));
    let grey = {w: 0, r: 0, g: 0, b: 0};
    const step = Math.max(1, Math.floor(Math.min(width, height) / 32));
    const add = (into, w, r, g, b) => {
        into.w += w;
        into.r += r * w;
        into.g += g * w;
        into.b += b * w;
    };
    for (let y = 0; y < height; y += step) {
        for (let x = 0; x < width; x += step) {
            const i = y * stride + x * channels;
            const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
            const a = channels === 4 ? pixels[i + 3] / 255 : 1;
            if (a < 0.5)
                continue;
            const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
            const saturation = max ? d / max : 0;
            if (saturation < 0.2 || max < 40) {
                add(grey, a, r, g, b);
                continue;
            }
            const hue = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
            add(buckets[Math.min(23, Math.floor(hue * 4))], a * saturation * (max / 255), r, g, b);
        }
    }
    const best = buckets.reduce((a, b) => (b.w > a.w ? b : a));
    const pick = best.w > 0 ? best : grey;
    if (!pick.w)
        return null;
    const c = {r: Math.round(pick.r / pick.w), g: Math.round(pick.g / pick.w), b: Math.round(pick.b / pick.w), a: 1};
    // Marks have to stand out on a dark bar and on a light one.
    const light = brightness(c);
    if (light < 0.35) {
        const t = (0.35 - light) / (1 - light);
        for (const k of ['r', 'g', 'b'])
            c[k] = Math.round(c[k] + (255 - c[k]) * t);
    }
    return c;
}
