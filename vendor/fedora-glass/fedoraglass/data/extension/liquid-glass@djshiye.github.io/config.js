// Reads ~/.config/liquid-glass/shell-glass.json, written by the Fedora Glass
// app, and reports changes. Anything missing or malformed falls back to the
// defaults, so a broken file never breaks the Shell.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {DEFAULT_LOOK} from './glass.js';
import {cleanMotion} from './curves.js';
import {cleanFrost} from './frostmath.js';
import {cleanQuality} from './tuning.js';

const MAX_BYTES = 64 * 1024;
const PARTS = ['panel', 'arcmenu', 'quicksettings', 'calendar'];

export const DEFAULTS = Object.freeze({
    panel: {enabled: true, behind: 'windows', look: {}},
    menus: {enabled: true, behind: 'windows', look: {}},
    // App windows: a narrower lens than the menus, and no colour bleed.
    // skip: the apps whose windows get no glass, the built-in ones first; solid: the
    // user's own ones among them (its tail), whose windows get a solid backdrop in
    // solidColor instead (windows.js).
    windows: {enabled: true, behind: 'windows', radius: 12, skip: [], solid: [], solidColor: '#242424',
        look: {refraction: 14, bend: 16, dispersion: 0.2, depth: 0.1, highlight: 0.45, bleed: 0, blur: 30}},
    overview: {enabled: true, blur: 40, brightness: 0.7},
    desktop: {startOnDesktop: false, overviewOff: false, altTabApps: false},
    // The glass lock screen: frost, darkening and tint of the sheet, the password card,
    // GNOME's clock look and place, and how the sheet slides away on unlock.
    lock: {enabled: true, blur: 60, dim: 0.72, tint: [0, 0, 0, 0.12], card: true,
        clockStyle: 'bold', clockPosition: 'gnome', slide: 'spring', slideMs: 450, bounce: 0.2,
        // Widgets on the lock screen (lockwidgets.js). Only the battery is on by default:
        // it tells a passer-by nothing about the owner.
        widgets: {battery: true, weather: false, weatherPlace: false, greeting: false, message: '',
            style: 'chips', hideNotifications: false}},
    look: {...DEFAULT_LOOK},
});

function num(v, fallback, min, max) {
    return typeof v === 'number' && Number.isFinite(v) ? Math.min(max, Math.max(min, v)) : fallback;
}

function cleanLook(raw, base) {
    const out = {...base};
    if (!raw || typeof raw !== 'object')
        return out;
    const ranges = {
        blur: [0, 100], refraction: [0, 80], bend: [0, 80], depth: [0, 1], dispersion: [0, 1],
        saturation: [0, 3], brightness: [0, 2], highlight: [0, 1], lightAngle: [-360, 360],
        shadow: [0, 1], bleed: [0, 1], adapt: [0, 1], lift: [0, 1], hairline: [0, 0.3], ceiling: [0, 1], floor: [0, 0.9], solid: [0, 1],
        pointerLight: [0, 1], motion: [0, 1], pressLight: [0, 1], liquid: [0.25, 2.5], rim: [0, 1], textShade: [0, 0.6], haze: [0, 0.7], shade: [0, 0.9],
    };
    // edgeLight is the newer name for highlight.
    if (typeof raw.highlight !== 'number' && typeof raw.edgeLight === 'number')
        raw = {...raw, highlight: raw.edgeLight};
    for (const [k, [lo, hi]] of Object.entries(ranges))
        out[k] = num(raw[k], base[k], lo, hi);
    if (Array.isArray(raw.tint) && raw.tint.length === 4)
        out.tint = raw.tint.map((v, i) => num(v, base.tint[i], 0, 1));
    if (Array.isArray(raw.milk) && raw.milk.length === 3)
        out.milk = raw.milk.map((v, i) => num(v, base.milk[i], 0, 1));
    if (Array.isArray(raw.veil) && raw.veil.length === 4)
        out.veil = raw.veil.map((v, i) => num(v, base.veil[i], 0, i === 3 ? 0.9 : 1));
    return out;
}

function cleanSurface(raw, def) {
    const out = {...def};
    if (!raw || typeof raw !== 'object')
        return out;
    if (typeof raw.enabled === 'boolean')
        out.enabled = raw.enabled;
    if ('behind' in def && (raw.behind === 'windows' || raw.behind === 'wallpaper'))
        out.behind = raw.behind;
    // Up to 48: the roundest corners Python writes are the windows' at the top of the Corner
    // roundness slider (43 px). A ceiling of 40 left their glass less round than the windows.
    if ('radius' in def)
        out.radius = num(raw.radius, def.radius, 0, 48);
    if ('blur' in def)
        out.blur = num(raw.blur, def.blur, 0, 100);
    if ('brightness' in def)
        out.brightness = num(raw.brightness, def.brightness, 0, 1);
    if ('look' in def && raw.look && typeof raw.look === 'object')
        out.look = {...def.look, ...raw.look};
    return out;
}

const CHOICES = {clockStyle: ['gnome', 'bold', 'thin'], clockPosition: ['gnome', 'top', 'middle'],
    slide: ['gnome', 'smooth', 'spring']};

function cleanLock(raw) {
    const def = DEFAULTS.lock;
    const out = {...def};
    if (!raw || typeof raw !== 'object')
        return out;
    for (const k of ['enabled', 'card'])
        out[k] = typeof raw[k] === 'boolean' ? raw[k] : def[k];
    // Never a sharp copy of the wallpaper behind the password, and never black.
    out.blur = num(raw.blur, def.blur, 10, 100);
    out.dim = num(raw.dim, def.dim, 0.35, 1);
    out.slideMs = num(raw.slideMs, def.slideMs, 150, 1500);
    out.bounce = num(raw.bounce, def.bounce, 0, 1);
    if (Array.isArray(raw.tint) && raw.tint.length === 4)
        out.tint = raw.tint.map((v, i) => num(v, def.tint[i], 0, 1)).map((v, i) => (i === 3 ? Math.min(v, 0.6) : v));
    for (const [k, list] of Object.entries(CHOICES))
        out[k] = list.includes(raw[k]) ? raw[k] : def[k];
    out.widgets = cleanWidgets(raw.widgets);
    return out;
}

const SKIP_MAX = 200;
const HEX6 = /^#[0-9a-fA-F]{6}$/;

/**
 * The apps without glass (windows.skip): at most 200 ids of under 200 characters. The
 * app writes the built-in ones first and the user's own from solidFrom on; those last
 * are `solid` (the tail of skip), and their windows get a solid backdrop in solidColor
 * (the theme's window colour, made opaque). A file without solidFrom has none.
 */
export function cleanSkip(raw) {
    const w = raw && typeof raw === 'object' ? raw : {};
    const list = Array.isArray(w.skip) ? w.skip : [];
    const from = Number.isInteger(w.solidFrom) ? Math.min(Math.max(w.solidFrom, 0), list.length) : list.length;
    const ok = s => typeof s === 'string' && s.length && s.length < 200;
    const builtIn = list.slice(0, from).filter(ok);
    const skip = [...builtIn, ...list.slice(from).filter(ok)].slice(0, SKIP_MAX);
    return {skip, solid: skip.slice(builtIn.length),
        solidColor: typeof w.solidColor === 'string' && HEX6.test(w.solidColor) ? w.solidColor.toLowerCase() : DEFAULTS.windows.solidColor};
}

// Per-app glass strength: the looks an app can pick besides the windows' own.
export const APP_LOOKS = ['solid', 'clearer'];

/**
 * The apps with their own glass strength (windows.appGlass): at most SKIP_MAX ids of under
 * 200 characters, in lower case (windows.js compares them so), each to 'solid' or 'clearer';
 * anything else is dropped. A Map, so an id like "__proto__" is just an id.
 */
export function cleanAppGlass(raw) {
    const out = new Map();
    if (!raw || typeof raw !== 'object' || Array.isArray(raw))
        return out;
    for (const [id, look] of Object.entries(raw)) {
        if (out.size >= SKIP_MAX)
            break;
        if (typeof id !== 'string' || !id.length || id.length >= 200 || !APP_LOOKS.includes(look))
            continue;
        const key = id.toLowerCase();
        if (!out.has(key))
            out.set(key, look);
    }
    return out;
}

/**
 * The two per-app looks (windows.appLooks), each the windows' look `base` with that look's
 * overrides, every value checked like the rest (cleanLook); a missing one is the windows' look.
 */
export function cleanAppLooks(raw, base) {
    const r = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
    const out = {};
    for (const name of APP_LOOKS) {
        const o = r[name];
        out[name] = o && typeof o === 'object' && !Array.isArray(o) ? cleanLook({...base, ...o}, base) : base;
    }
    return out;
}

const MESSAGE_MAX = 120;

/** The owner's lock screen message: plain text on one or two lines, short, no control characters. */
export function cleanMessage(raw) {
    if (typeof raw !== 'string')
        return '';
    // eslint-disable-next-line no-control-regex
    return [...raw.replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]+/g, ' ').replace(/\s+/g, ' ').trim()]
        .slice(0, MESSAGE_MAX).join('').trim();
}

function cleanWidgets(raw) {
    const def = DEFAULTS.lock.widgets;
    const out = {...def};
    if (!raw || typeof raw !== 'object')
        return out;
    for (const k of ['battery', 'weather', 'weatherPlace', 'greeting', 'hideNotifications'])
        out[k] = typeof raw[k] === 'boolean' ? raw[k] : def[k];
    out.style = ['chips', 'plain'].includes(raw.style) ? raw.style : def.style;
    out.message = cleanMessage(raw.message);
    return out;
}

export function parse(text) {
    let raw = {};
    try {
        raw = JSON.parse(text);
    } catch {
        raw = {};
    }
    if (!raw || typeof raw !== 'object')
        raw = {};
    const look = cleanLook(raw.look, DEFAULTS.look);
    const cfg = {look};
    for (const name of ['panel', 'menus', 'windows', 'overview']) {
        cfg[name] = cleanSurface(raw[name], DEFAULTS[name]);
        if (cfg[name].look)
            cfg[name].look = cleanLook(cfg[name].look, look);
    }
    const desktop = raw.desktop && typeof raw.desktop === 'object' ? raw.desktop : {};
    cfg.desktop = {};
    for (const [k, v] of Object.entries(DEFAULTS.desktop))
        cfg.desktop[k] = typeof desktop[k] === 'boolean' ? desktop[k] : v;
    Object.assign(cfg.windows, cleanSkip(raw.windows));
    // Terminal windows can have their own look; it starts from the app windows' one.
    const tl = raw.windows && typeof raw.windows === 'object' ? raw.windows.terminalLook : null;
    cfg.windows.terminalLook = tl && typeof tl === 'object' ? cleanLook({...cfg.windows.look, ...tl}, cfg.windows.look) : null;
    // Apps with their own glass strength (more solid or clearer), and those two looks.
    const rw = raw.windows && typeof raw.windows === 'object' ? raw.windows : {};
    cfg.windows.appGlass = cleanAppGlass(rw.appGlass);
    cfg.windows.appLooks = cleanAppLooks(rw.appLooks, cfg.windows.look);
    // The same two, on the terminals' own look; none (a terminal then uses appLooks) in an older file.
    cfg.windows.terminalAppLooks = cfg.windows.terminalLook && rw.terminalAppLooks && typeof rw.terminalAppLooks === 'object'
        ? cleanAppLooks(rw.terminalAppLooks, cfg.windows.terminalLook) : null;
    // Window and panel animations: unknown names fall back to the defaults, numbers are clamped.
    cfg.animations = cleanMotion(raw.animations);
    cfg.lock = cleanLock(raw.lock);
    cfg.glide = cleanGlide(raw.glide);
    // Menus grow out of the button that opened them (follower.js).
    cfg.grow = {enabled: !(raw.grow && typeof raw.grow === 'object' && raw.grow.enabled === false),
        // And, opt-in, its glass melts out of the panel's as it grows (follower.js melt).
        melt: !!(raw.grow && typeof raw.grow === 'object' && raw.grow.melt === true)};
    // Glass quality: auto, full, lighter or lightest (speed.js), and at most lighter on
    // battery or in Power Saver unless the app's switch for that is off.
    const speed = raw.speed && typeof raw.speed === 'object' ? raw.speed : {};
    cfg.speed = {quality: cleanQuality(raw.speed), lighterOnBattery: speed.lighterOnBattery !== false};
    // The "Glass" tile in Quick Settings that pauses the glass (quicktoggle.js); on unless it says off.
    cfg.quickToggle = {enabled: !(raw.quickToggle && typeof raw.quickToggle === 'object' && raw.quickToggle.enabled === false)};
    // Weather frost (frost.js): off unless the user turned it on.
    cfg.weather = cleanFrost(raw.weather);
    cfg.popupCss = cleanPopupCss(raw.popupCss);
    // While paused or in safe mode: the theme's surfaces nearly solid (paused.js), with the
    // same checks as the pop-up rules; how solid Dash to Panel's panel gets then.
    cfg.pausedCss = cleanPopupCss(raw.pausedCss);
    cfg.pausedAlpha = num(raw.pausedAlpha, 0.96, 0, 1);
    // Each part of the Shell can have its own look; missing parts follow the panel or menus.
    cfg.parts = {};
    const parts = raw.parts && typeof raw.parts === 'object' ? raw.parts : {};
    for (const name of PARTS) {
        const base = name === 'panel' ? cfg.panel : cfg.menus;
        const part = parts[name];
        cfg.parts[name] = part && typeof part === 'object' && part.look && typeof part.look === 'object'
            ? {...base, look: cleanLook(part.look, base.look)} : base;
    }
    return cfg;
}

// The pop-up rules the extension loads as its own stylesheet (popupstyle.js). Plain
// rules only: no @import, url() or escapes, so it can never pull in another file.
export const POPUP_CSS_MAX = 16 * 1024;

export function cleanPopupCss(raw) {
    if (typeof raw !== 'string' || raw.length > POPUP_CSS_MAX || /@|url\s*\(|\\/i.test(raw))
        return '';
    return raw;
}

// The hover highlight that glides along the taskbar. The colour goes into a
// style string, so only plain rgba()/hex colours get through.
const GLIDE_COLOR = /^(#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*(0|1|0?\.\d+)\s*)?\))$/;

export function cleanGlide(raw) {
    const g = raw && typeof raw === 'object' ? raw : {};
    const radius = Number.isFinite(g.radius) ? Math.round(Math.min(48, Math.max(0, g.radius))) : 8;
    return {
        enabled: g.enabled === true,
        color: typeof g.color === 'string' && GLIDE_COLOR.test(g.color) ? g.color : 'rgba(255,255,255,0.08)',
        radius,
    };
}

export class Config {
    constructor(onChange) {
        this._onChange = onChange;
        this._dir = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_config_dir(), 'liquid-glass']));
        this._file = this._dir.get_child('shell-glass.json');
        this._timeout = 0;
        this.value = this._read();
        // Watch the folder: the app replaces the file atomically, which a file monitor can miss.
        try {
            this._monitor = this._dir.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
            this._monitorId = this._monitor.connect('changed', (_m, file, other) => {
                if (file?.get_basename() === 'shell-glass.json' || other?.get_basename() === 'shell-glass.json')
                    this._queue();
            });
        } catch {
            this._monitor = null;
        }
    }

    _read() {
        try {
            const info = this._file.query_info('standard::size,standard::type', Gio.FileQueryInfoFlags.NONE, null);
            if (info.get_file_type() !== Gio.FileType.REGULAR || info.get_size() > MAX_BYTES)
                return parse('{}');
            const [, bytes] = this._file.load_contents(null);
            return parse(new TextDecoder().decode(bytes));
        } catch {
            return parse('{}');
        }
    }

    _queue() {
        if (this._timeout)
            return;
        this._timeout = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 60, () => {
            this._timeout = 0;
            this.value = this._read();
            this._onChange(this.value);
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        if (this._timeout)
            GLib.source_remove(this._timeout);
        this._timeout = 0;
        if (this._monitor) {
            this._monitor.disconnect(this._monitorId);
            this._monitor.cancel();
            this._monitor = null;
        }
    }
}
