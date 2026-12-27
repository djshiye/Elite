// SPDX-License-Identifier: GPL-2.0-or-later
// A small drawing of a screen with the bar on it, redrawn as settings change.
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gtk from 'gi://Gtk';

import {label} from './rows.js';

function rounded(cr, x, y, w, h, radius) {
    const r = Math.max(0, Math.min(radius, w / 2, h / 2));
    cr.newSubPath();
    cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
    cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    cr.arc(x + r, y + r, r, Math.PI, 3 * Math.PI / 2);
    cr.closePath();
}

const colour = (text, fallback) => {
    const rgba = new Gdk.RGBA();
    if (!text || !rgba.parse(text))
        rgba.parse(fallback);
    return rgba;
};

// How each thing on the bar is drawn: the lengths of its shapes, in icon sizes.
const SHAPES = {
    showAppsButton: [1], activitiesButton: [1.2], leftBox: [0.5], taskbar: [1, 1, 1, 1], centerBox: [0.5],
    rightBox: [0.5], dateMenu: [1.8], systemMenu: [1.4], desktopButton: [0.25],
};

/** `bar()` returns {edge, size, length, anchor, elements} of the screen being set up. */
export function createPreview(ctx, bar) {
    const area = new Gtk.DrawingArea({content_width: 320, content_height: 180, halign: Gtk.Align.CENTER});
    label(area, 'Preview of where the bar sits on the screen');
    const {settings} = ctx;

    area.set_draw_func((_area, cr, width, height) => {
        const {edge, size, length, anchor, elements} = bar();
        const dark = Adw.StyleManager.get_default().dark;
        const scale = width / 1600;

        // The screen: a soft wallpaper.
        rounded(cr, 0, 0, width, height, 10);
        cr.clip();
        const [a, b] = dark ? [[0.16, 0.22, 0.36], [0.30, 0.20, 0.36]] : [[0.62, 0.74, 0.92], [0.80, 0.70, 0.90]];
        for (let y = 0; y < height; y += 2) {
            const t = y / height;
            cr.setSourceRGB(...a.map((v, i) => v + (b[i] - v) * t));
            cr.rectangle(0, y, width, 2);
            cr.fill();
        }

        const vertical = edge === 'LEFT' || edge === 'RIGHT';
        const margin = settings.get_int('panel-top-bottom-margins') * scale * 2;
        const side = settings.get_int('panel-side-margins') * scale * 2;
        const thick = Math.max(8, size * scale * 1.8);
        const run = (vertical ? height : width) - side * 2;
        const icon = thick * 0.56;
        const gap = icon * 0.45;
        // What is on the bar, as little shapes: how long each is, along the bar.
        const shapes = {stackedTL: [], centerMonitor: [], centered: [], stackedBR: []};
        for (const {element, visible, position} of elements) {
            if (visible)
                shapes[position].push(...(SHAPES[element] ?? []).map(n => n * icon));
        }
        const extent = list => list.reduce((sum, n) => sum + n + gap, 0);
        const fitted = extent(Object.values(shapes).flat()) + gap;
        const long = Math.max(thick, length === -1 ? Math.min(run, fitted) : run * length / 100);
        const spare = Math.max(0, run - long);
        const start = side + (anchor === 'START' ? 0 : anchor === 'END' ? spare : spare / 2);
        const across = edge === 'TOP' || edge === 'LEFT'
            ? margin : (vertical ? width : height) - margin - thick;
        const [x, y, w, h] = vertical ? [across, start, thick, long] : [start, across, long, thick];

        const custom = settings.get_boolean('trans-use-custom-bg');
        const bg = colour(custom ? settings.get_string('trans-bg-color') : '', dark ? '#17181c' : '#fafafa');
        const opacity = settings.get_boolean('trans-use-custom-opacity')
            ? settings.get_double('trans-panel-opacity') : 0.92;
        const radius = settings.get_int('global-border-radius') * 4 * scale * 2.5;
        rounded(cr, x, y, w, h, radius);
        cr.setSourceRGBA(bg.red, bg.green, bg.blue, opacity);
        cr.fill();

        // Ink that can be read on the bar's colour.
        const ink = 0.299 * bg.red + 0.587 * bg.green + 0.114 * bg.blue > 0.5 ? 0.1 : 0.95;
        const inset = (thick - icon) / 2;
        const draw = (list, from) => {
            let along = from;
            for (const n of list) {
                const [px, py] = vertical ? [x + inset, y + along] : [x + along, y + inset];
                rounded(cr, px, py, vertical ? icon : n, vertical ? n : icon, Math.min(icon, n) * 0.3);
                cr.setSourceRGBA(ink, ink, ink, 0.55);
                cr.fill();
                along += n + gap;
            }
        };
        cr.save();
        rounded(cr, x, y, w, h, radius);
        cr.clip();
        const end = long - extent(shapes.stackedBR);
        draw(shapes.stackedTL, gap);
        draw(shapes.stackedBR, end);
        draw(shapes.centerMonitor, (long - extent(shapes.centerMonitor) + gap) / 2);
        const before = gap + extent(shapes.stackedTL);
        draw(shapes.centered, before + Math.max(0, end - before - extent(shapes.centered)) / 2);
        cr.restore();
        cr.$dispose();
    });

    ctx.watchScreens([
        'panel-position', 'panel-size', 'panel-positions', 'panel-sizes', 'panel-lengths', 'panel-anchors',
        'panel-top-bottom-margins', 'panel-side-margins', 'global-border-radius', 'primary-monitor',
        'trans-use-custom-bg', 'trans-bg-color', 'trans-use-custom-opacity', 'trans-panel-opacity',
        'panel-element-positions',
    ], () => area.queue_draw());
    const style = Adw.StyleManager.get_default();
    const id = style.connect('notify::dark', () => area.queue_draw());
    ctx.window.connect('close-request', () => {
        style.disconnect(id);
        return false;
    });
    return area;
}
