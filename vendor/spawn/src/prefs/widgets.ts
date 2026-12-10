// Small builders for settings-bound Adwaita rows, shared by every prefs page.
//
// Public API:
//   watch(ctx, widget, keys, cb)       call cb when any of `keys` changes; disconnected when the prefs
//                                      window closes (or the widget is destroyed)
//   trackSubpageDisposer(dispose)      hand a handler's disposer to the sub-page being built, so it is released when
//                                      that page is opened again (no-op outside subpageRow)
//   onWindowClose(ctx, fn)             run fn once when the prefs window closes
//   label(widget, text)                sets the accessible label of a widget
//   spinBounds(raw, key, min, max)     [min, max] of a spin row: the schema's <range> when the key has one
//   switchRow / spinRow / enumRow / entryRow / colorRow
//   optionalColorRow / optionalSpinRow  expander rows with an enable switch for the (bs) / (bi) override keys
//   group(title, rows, {description?, reset?})   PreferencesGroup with an optional revert icon button
//   resetButton(ctx, title, keys, onReset, extra?)  small revert icon button, shown only while `keys` differ from
//                                      their defaults (live); `extra` adds an own "modified" test and its keys
//   isModified(ctx, keys)              true when any key holds a user value different from its default
//   LIST_ICON_SIZE / SYMBOLIC_ICON_SIZE  list row icon sizes: 32 px full-colour, 16 px symbolic
//   listIcon(icon, fallback?)          image that never comes out blank: a name the theme lacks falls
//                                      back to its non-symbolic form, then to application-x-executable(-symbolic)
//   resetKeys(ctx, keys)               resets keys (one SpawnSettings.batch(); ctx.settings.raw is never delayed)
//   resetWithUndo(ctx, keys, message)  resetKeys + a toast whose Undo button restores the old values
//   toast(ctx, message, undo?)         plain-text toast; with `undo` it shows an Undo button (8 s)
//   subpageRow(ctx, spec)              a row with a chevron that slides in a sub-page (built fresh on every open);
//                                      the less-used settings live there so each main page stays short

import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

import type {SettingKey} from '../core/settings.js';
import type {PrefsContext} from './context.js';

/**
 * Icon sizes at the start of a list row, as in the GNOME HIG: full-colour app icons are LIST_ICON_SIZE, symbolic
 * glyphs SYMBOLIC_ICON_SIZE, centred in a LIST_ICON_SIZE-wide slot so the titles of a mixed list line up.
 */
export const LIST_ICON_SIZE = 32;
export const SYMBOLIC_ICON_SIZE = 16;

/** True when the icon theme can draw `name`. */
function themeHas(name: string): boolean {
    const display = Gdk.Display.get_default();
    return display ? Gtk.IconTheme.get_for_display(display).has_icon(name) : true;
}

/** The first of the themed `names` (then their non-symbolic forms, then the fallbacks) that the theme has. */
export function resolveIconName(names: readonly string[], fallback = 'application-x-executable-symbolic'): string {
    const candidates = [
        ...names,
        ...names.map(n => n.replace(/-symbolic$/, '')),
        fallback,
        fallback.replace(/-symbolic$/, ''),
        'application-x-executable-symbolic',
        'application-x-executable',
    ];
    return candidates.find(n => n !== '' && themeHas(n)) ?? fallback;
}

/** The row icon of every settings list (see LIST_ICON_SIZE), with a fallback icon instead of a blank image. */
export function listIcon(icon: Gio.Icon | string, fallback?: string): Gtk.Image {
    let image: Gtk.Image;
    let symbolic = false;
    if (typeof icon === 'string' || icon instanceof Gio.ThemedIcon) {
        const name = resolveIconName(typeof icon === 'string' ? [icon] : icon.get_names(), fallback);
        symbolic = name.endsWith('-symbolic');
        image = new Gtk.Image({icon_name: name});
    } else {
        image = new Gtk.Image({gicon: icon});
    }
    image.set_pixel_size(symbolic ? SYMBOLIC_ICON_SIZE : LIST_ICON_SIZE);
    image.set_size_request(LIST_ICON_SIZE, -1);
    return image;
}

export type Option = readonly [nick: string, label: string];

// A settings handler's closure references its widget, so the widget is never finalized while the
// Settings object lives and its `destroy` handler would never run. Handlers are therefore
// disposed with the window (close-request), which is also where stale callbacks would hurt.
const closers = new WeakMap<Gtk.Window, Array<() => void>>();

/** Runs `fn` once when the prefs window closes; the returned function drops it again. */
export function onWindowClose(ctx: PrefsContext, fn: () => void): () => void {
    let list = closers.get(ctx.window);
    if (!list) {
        const fresh: Array<() => void> = [];
        list = fresh;
        closers.set(ctx.window, fresh);
        ctx.window.connect('close-request', () => {
            for (const close of fresh.splice(0))
                close();
            return false;
        });
    }
    const registered = list;
    registered.push(fn);
    return () => {
        const at = registered.indexOf(fn);
        if (at >= 0)
            registered.splice(at, 1);
    };
}

/** Connects `raw` signals and disconnects them when `dispose` runs; safe to call dispose twice. */
export function connectDisposable(raw: Gio.Settings, signals: ReadonlyArray<readonly [string, () => void]>): () => void {
    const connect = (name: string, cb: () => void): number => (raw as unknown as {connect(n: string, f: () => void): number}).connect(name, cb);
    const ids = signals.map(([name, cb]) => connect(name, cb));
    let done = false;
    return () => {
        if (done)
            return;
        done = true;
        ids.forEach(id => raw.disconnect(id));
    };
}

/** While a sub-page is being built, the disposers of every watch() made for it (see subpageRow). */
let collecting: Array<() => void> | null = null;

/** Lets a widget that connects its own settings handler have it released with its sub-page, like watch() does. */
export function trackSubpageDisposer(dispose: () => void): void {
    collecting?.push(dispose);
}

export function watch(ctx: PrefsContext, widget: Gtk.Widget, keys: readonly SettingKey[], cb: () => void): void {
    const disconnect = connectDisposable(ctx.settings.raw, keys.map(key => [`changed::${key}`, cb] as const));
    const unregister = onWindowClose(ctx, disconnect);
    const dispose = (): void => {
        disconnect();
        unregister();
    };
    trackSubpageDisposer(dispose);
    widget.connect('destroy', dispose);
}

/** Sets the accessible name of a widget (icon-only buttons, spin buttons, colour buttons). */
export function label(widget: Gtk.Widget, text: string): void {
    widget.update_property([Gtk.AccessibleProperty.LABEL], [text]);
}

/** Plain-text toast (no Pango markup, so `&` and `<` in names are safe). `undo` adds an Undo button. */
export function toast(ctx: PrefsContext, message: string, undo?: () => void): void {
    const t = new Adw.Toast({title: message, use_markup: false, timeout: undo ? 8 : 3});
    if (undo) {
        t.set_button_label('Undo');
        t.connect('button-clicked', undo);
    }
    ctx.window.add_toast(t);
}

export function resetKeys(ctx: PrefsContext, keys: readonly SettingKey[]): void {
    // Not ctx.settings.raw.delay(): GSettings cannot leave delay mode, so later writes would stay pending.
    ctx.settings.batch(tx => {
        for (const key of keys)
            tx.reset(key);
    });
}

/** Resets `keys` (and the listed folders) and offers to bring the previous values back. */
export function resetWithUndo(ctx: PrefsContext, keys: readonly SettingKey[], message: string, folderIds: readonly string[] = []): void {
    const before = ctx.settings.snapshot(keys, folderIds);
    for (const id of folderIds)
        ctx.settings.deleteFolder(id);
    resetKeys(ctx, keys);
    toast(ctx, message, () => ctx.settings.restore(before));
}

/** True when a key holds a user value that differs from the schema default. */
export function isModified(ctx: PrefsContext, keys: readonly SettingKey[]): boolean {
    const raw = ctx.settings.raw;
    return keys.some(key => {
        const user = raw.get_user_value(key);
        const def = raw.get_default_value(key);
        return user !== null && def !== null && !user.equal(def);
    });
}

/**
 * A small revert icon for a group header. It is only visible while one of `keys` differs from its default
 * (`extra` can add a test for state outside those keys, e.g. folders) and follows the settings live.
 */
export function resetButton(
    ctx: PrefsContext,
    title: string,
    keys: readonly SettingKey[],
    onReset: () => void,
    extra?: {modified: () => boolean; keys: readonly SettingKey[]},
): Gtk.Button {
    const button = new Gtk.Button({
        icon_name: 'edit-undo-symbolic',
        valign: Gtk.Align.CENTER,
        css_classes: ['flat'],
        tooltip_text: 'Reset to defaults',
        visible: false,
    });
    label(button, `Reset ${title} to defaults`);
    button.connect('clicked', onReset);
    const update = (): void => button.set_visible(isModified(ctx, keys) || (extra?.modified() ?? false));
    update();
    watch(ctx, button, [...keys, ...(extra?.keys ?? [])], update);
    return button;
}

export function group(
    ctx: PrefsContext,
    title: string,
    rows: readonly Gtk.Widget[],
    opts: {description?: string; reset?: readonly SettingKey[]; suffix?: Gtk.Widget} = {},
): Adw.PreferencesGroup {
    const g = new Adw.PreferencesGroup({title});
    if (opts.description)
        g.set_description(opts.description);
    for (const row of rows)
        g.add(row);
    if (opts.suffix) {
        g.set_header_suffix(opts.suffix);
    } else if (opts.reset) {
        const keys = opts.reset;
        const button = resetButton(ctx, title, keys, () => resetWithUndo(ctx, keys, `${title} reset to defaults`));
        g.set_header_suffix(button);
    }
    return g;
}

export function switchRow(ctx: PrefsContext, key: SettingKey, title: string, subtitle?: string): Adw.SwitchRow {
    const row = new Adw.SwitchRow({title});
    if (subtitle)
        row.set_subtitle(subtitle);
    ctx.settings.raw.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
    return row;
}

export function spinAdjustment(value: number, min: number, max: number, step = 1): Gtk.Adjustment {
    return new Gtk.Adjustment({lower: min, upper: max, step_increment: step, page_increment: step * 5, value});
}

/** [min, max] for a spin row on `key`: the schema's <range> when the key has one, else the caller's bounds. */
export function spinBounds(raw: Gio.Settings, key: string, min: number, max: number): [number, number] {
    try {
        const [kind, range] = raw.settings_schema.get_key(key).get_range().deepUnpack() as [string, GLib.Variant];
        if (kind === 'range') {
            const [lo, hi] = range.deepUnpack() as [number, number];
            return [lo, hi];
        }
    } catch {
        // no such key / no range: use the caller's bounds
    }
    return [min, max];
}

/** A spin value that displays as a word (e.g. -1 as "Default"); the stored number is unchanged. */
export interface SpecialValue {value: number; label: string}

/** Shows `special.label` instead of the number when the row's value equals `special.value`. */
export function showSpecialValues(row: Adw.SpinRow, specials: readonly SpecialValue[]): void {
    if (specials.length === 0)
        return;
    row.set_width_chars(9);
    row.connect('output', () => {
        const hit = specials.find(s => s.value === Math.round(row.value));
        if (!hit)
            return false;
        row.set_text(hit.label);
        return true;
    });
}

export function spinRow(
    ctx: PrefsContext,
    key: SettingKey,
    title: string,
    min: number,
    max: number,
    opts: {step?: number; subtitle?: string; special?: readonly SpecialValue[]} = {},
): Adw.SpinRow {
    // The schema is the truth for ranged keys: a valid stored value must never show clamped (a click would write it).
    const [lo, hi] = spinBounds(ctx.settings.raw, key, min, max);
    const row = new Adw.SpinRow({
        title,
        adjustment: spinAdjustment(ctx.settings.get(key) as number, lo, hi, opts.step ?? 1),
    });
    if (opts.subtitle)
        row.set_subtitle(opts.subtitle);
    ctx.settings.raw.bind(key, row, 'value', Gio.SettingsBindFlags.DEFAULT);
    showSpecialValues(row, opts.special ?? []);
    return row;
}

export function entryRow(ctx: PrefsContext, key: SettingKey, title: string): Adw.EntryRow {
    const row = new Adw.EntryRow({title});
    ctx.settings.raw.bind(key, row, 'text', Gio.SettingsBindFlags.DEFAULT);
    return row;
}

/** ComboRow over an enum key (stored as its nick string). */
export function enumRow(ctx: PrefsContext, key: SettingKey, title: string, options: readonly Option[], subtitle?: string): Adw.ComboRow {
    const raw = ctx.settings.raw;
    const row = new Adw.ComboRow({title, model: Gtk.StringList.new(options.map(o => o[1]))});
    if (subtitle)
        row.set_subtitle(subtitle);
    const sync = (): void => {
        const idx = options.findIndex(o => o[0] === raw.get_string(key));
        if (idx >= 0 && row.selected !== idx)
            row.selected = idx;
    };
    sync();
    row.connect('notify::selected', () => {
        const nick = options[row.selected]?.[0];
        if (nick !== undefined && raw.get_string(key) !== nick)
            raw.set_string(key, nick);
    });
    watch(ctx, row, [key], sync);
    return row;
}

function parseColor(text: string): Gdk.RGBA {
    const rgba = new Gdk.RGBA();
    if (!rgba.parse(text))
        rgba.parse('rgba(0,0,0,0)');
    return rgba;
}

function colorButton(title: string, initial: string, onChange: (css: string) => void, dialogTitle = title): {button: Gtk.ColorDialogButton; set(css: string): void} {
    const button = new Gtk.ColorDialogButton({
        dialog: new Gtk.ColorDialog({title: dialogTitle, with_alpha: true, modal: true}),
        valign: Gtk.Align.CENTER,
    });
    let syncing = true;
    button.set_rgba(parseColor(initial));
    syncing = false;
    button.connect('notify::rgba', () => {
        if (!syncing)
            onChange(button.get_rgba().to_string());
    });
    return {
        button,
        set(css: string) {
            if (button.get_rgba().to_string() === parseColor(css).to_string())
                return;
            syncing = true;
            button.set_rgba(parseColor(css));
            syncing = false;
        },
    };
}

export function colorRow(ctx: PrefsContext, key: SettingKey, title: string, subtitle?: string, groupTitle?: string): Adw.ActionRow {
    const row = new Adw.ActionRow({title});
    if (subtitle)
        row.set_subtitle(subtitle);
    const c = colorButton(title, ctx.settings.get(key) as string, css => {
        if (ctx.settings.get(key) !== css)
            ctx.settings.set(key, css as never);
    }, `Choose ${title} Colour`);
    label(c.button, groupTitle ? `${groupTitle}: ${title}` : title);
    row.add_suffix(c.button);
    row.set_activatable_widget(c.button);
    watch(ctx, row, [key], () => c.set(ctx.settings.get(key) as string));
    return row;
}

/** Row for a `(bs)` key: a switch that turns the override on plus a colour button. */
/**
 * Row for a `(bs)` key: GNOME's pattern for an optional override, an expander row whose header switch turns
 * it on (one control per row) with the colour inside. The subtitle says what is used now.
 */
export function optionalColorRow(ctx: PrefsContext, key: SettingKey, title: string, groupTitle?: string): Adw.ExpanderRow {
    const read = (): [boolean, string] => ctx.settings.get(key) as [boolean, string];
    const row = new Adw.ExpanderRow({title, show_enable_switch: true, enable_expansion: read()[0]});
    const c = colorButton(title, read()[1], css => {
        const [on, current] = read();
        if (current !== css)
            ctx.settings.set(key, [on, css] as never);
    }, `Choose ${groupTitle ? `${groupTitle} ` : ''}${title} Colour`);
    label(c.button, groupTitle ? `${groupTitle}: ${title}` : title);
    const inner = new Adw.ActionRow({title: 'Colour', activatable_widget: c.button});
    inner.add_suffix(c.button);
    row.add_row(inner);
    const subtitle = (): void => row.set_subtitle(read()[0] ? 'Custom' : 'Theme default');
    subtitle();
    row.connect('notify::enable-expansion', () => {
        const [on, css] = read();
        if (on !== row.enable_expansion)
            ctx.settings.set(key, [row.enable_expansion, css] as never);
        subtitle();
    });
    watch(ctx, row, [key], () => {
        const [on, css] = read();
        if (row.enable_expansion !== on)
            row.set_enable_expansion(on);
        c.set(css);
        subtitle();
    });
    return row;
}

/** Row for a `(bi)` key: like optionalColorRow, with a spin row inside (`unit` is shown in the subtitle). */
export function optionalSpinRow(ctx: PrefsContext, key: SettingKey, title: string, min: number, max: number, inner = 'Size', unit = 'px'): Adw.ExpanderRow {
    const read = (): [boolean, number] => ctx.settings.get(key) as [boolean, number];
    const row = new Adw.ExpanderRow({title, show_enable_switch: true, enable_expansion: read()[0]});
    const spin = new Adw.SpinRow({title: inner, adjustment: spinAdjustment(read()[1], min, max)});
    row.add_row(spin);
    const subtitle = (): void => {
        const [on, value] = read();
        row.set_subtitle(on ? `${value} ${unit}` : 'Theme default');
    };
    subtitle();
    row.connect('notify::enable-expansion', () => {
        const [on, value] = read();
        if (on !== row.enable_expansion)
            ctx.settings.set(key, [row.enable_expansion, value] as never);
        subtitle();
    });
    // set_value() from the watcher clamps to the spin's bounds; that must not be written back over an external value.
    let syncing = false;
    spin.connect('notify::value', () => {
        if (syncing)
            return;
        const [on, value] = read();
        const v = Math.round(spin.value);
        if (value !== v)
            ctx.settings.set(key, [on, v] as never);
    });
    watch(ctx, row, [key], () => {
        const [on, value] = read();
        if (row.enable_expansion !== on)
            row.set_enable_expansion(on);
        if (Math.round(spin.value) !== value) {
            syncing = true;
            try {
                spin.set_value(value);
            } finally {
                syncing = false;
            }
        }
        subtitle();
    });
    return row;
}

export interface SubpageSpec {
    title: string;
    /** Shown under the row's title; a function is re-read whenever one of `keys` changes. */
    subtitle?: string | (() => string);
    keys?: readonly SettingKey[];
    icon?: string;
    /** Extra words the window search should find this sub-page by (its row titles are found automatically). */
    keywords?: readonly string[];
    /** True when only `keywords` should be searchable (the sub-page lists settings of another app, not Spawn's). */
    keywordsOnly?: boolean;
    /** Builds the sub-page's content. Called on every open, so the page always shows the current values. */
    build: () => Adw.PreferencesPage | readonly Adw.PreferencesGroup[];
}

/** A row with a chevron that slides in a sub-page with its own header bar and Back button. */
export function subpageRow(ctx: PrefsContext, spec: SubpageSpec): Adw.ActionRow {
    const row = new Adw.ActionRow({title: spec.title, activatable: true});
    if (spec.icon)
        row.add_prefix(new Gtk.Image({icon_name: spec.icon}));
    row.add_suffix(new Gtk.Image({icon_name: 'go-next-symbolic', accessible_role: Gtk.AccessibleRole.PRESENTATION}));
    const subtitle = spec.subtitle;
    if (typeof subtitle === 'function') {
        const refresh = (): void => row.set_subtitle(subtitle());
        refresh();
        watch(ctx, row, spec.keys ?? [], refresh);
    } else if (subtitle) {
        row.set_subtitle(subtitle);
    }
    // The handlers closures keep a popped page's widgets alive, so their 'destroy' never comes: the previous visit's
    // watchers are released when the page is opened again (it cannot be on screen then: only its parent page has the row).
    let disposePrevious: (() => void) | null = null;
    const open = (): void => {
        disposePrevious?.();
        const outer = collecting;
        const mine: Array<() => void> = [];
        collecting = mine;
        let built: ReturnType<SubpageSpec['build']>;
        try {
            built = spec.build();
        } finally {
            collecting = outer;
        }
        disposePrevious = () => mine.splice(0).forEach(dispose => dispose());
        let content: Adw.PreferencesPage;
        if (built instanceof Adw.PreferencesPage) {
            content = built;
        } else {
            content = new Adw.PreferencesPage();
            for (const g of built)
                content.add(g);
        }
        const view = new Adw.ToolbarView({content});
        view.add_top_bar(new Adw.HeaderBar());
        ctx.window.push_subpage(new Adw.NavigationPage({title: spec.title, child: view}));
    };
    row.connect('activated', open);
    opener.set(row, open);
    return row;
}

function findListBox(widget: Gtk.Widget): Gtk.ListBox | null {
    for (let child = widget.get_first_child(); child; child = child.get_next_sibling()) {
        if (child instanceof Gtk.ListBox)
            return child;
        const found = findListBox(child);
        if (found)
            return found;
    }
    return null;
}

const opener = new WeakMap<Adw.ActionRow, () => void>();

/** Every row and group title in a built sub-page (what the window search should find). */
function collectTitles(widget: Gtk.Widget, into: Set<string>): void {
    for (let child = widget.get_first_child(); child; child = child.get_next_sibling()) {
        if (child instanceof Adw.PreferencesRow || child instanceof Adw.PreferencesGroup) {
            const title = child.get_title().trim();
            if (title !== '')
                into.add(title);
        }
        collectTitles(child, into);
    }
}

/**
 * The window search only sees rows of the main pages, so the settings that live on a sub-page could not be found.
 * Once the page is up, one invisible "search proxy" row per setting title (plus the spec's keywords) is added to
 * `parent`, next to the sub-page's own row; choosing a search result opens the sub-page. Built lazily (idle) so
 * the window opens at once.
 */
export function addSearchProxies(parent: Adw.PreferencesGroup, rows: ReadonlyArray<readonly [Adw.ActionRow, SubpageSpec]>): void {
    GLib.idle_add(GLib.PRIORITY_LOW, () => {
        if (!parent.get_root()) // the window closed before the idle ran: nothing to add to
            return GLib.SOURCE_REMOVE;
        const made: Gtk.Widget[] = [];
        const where = parent.get_ancestor(Adw.PreferencesPage.$gtype) as Adw.PreferencesPage | null;
        for (const [real, spec] of rows) {
            const titles = new Set<string>(spec.keywords ?? []);
            const outer = collecting;
            const mine: Array<() => void> = [];
            collecting = mine;
            try {
                const built = spec.keywordsOnly ? [] : spec.build();
                const pages = built instanceof Adw.PreferencesPage ? [built] : built;
                for (const g of pages)
                    collectTitles(g, titles);
                for (const g of built instanceof Adw.PreferencesPage ? [] : built) {
                    const t = g.get_title().trim();
                    if (t !== '')
                        titles.add(t);
                }
            } catch (e) {
                console.error(`Spawn: search keywords for “${spec.title}”: ${e}`);
            } finally {
                collecting = outer;
                mine.splice(0).forEach(dispose => dispose());
            }
            titles.delete(spec.title);
            const trail = `${where?.get_title() ?? ''} › ${spec.title}`;
            for (const title of titles) {
                const proxy = new Adw.ActionRow({title: `${title} · ${spec.title}`, subtitle: trail, activatable: true});
                proxy.connect('activated', () => opener.get(real)?.());
                proxy.set_can_focus(false);
                // Choosing a search result makes libadwaita switch to the row's page, make the row focusable and
                // focus it. The proxy cannot take the focus (the list skips it), so that moment opens the sub-page.
                proxy.connect('notify::can-focus', () => {
                    if (!proxy.can_focus)
                        return;
                    proxy.set_can_focus(false);
                    GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                        opener.get(real)?.();
                        return GLib.SOURCE_REMOVE;
                    });
                });
                proxy.update_state([Gtk.AccessibleState.HIDDEN], [true]);
                made.push(proxy);
                parent.add(proxy);
            }
        }
        // The list box of the group skips the proxies when laying out (they take no room), but they stay
        // visible widgets, so the window search still finds them.
        const list = findListBox(parent);
        const mine = new Set<Gtk.Widget>(made);
        list?.set_filter_func(row => !mine.has(row.get_child() as Gtk.Widget) && !mine.has(row));
        return GLib.SOURCE_REMOVE;
    });
}

/** A group of sub-page rows with no title (the "more settings" block at the end of a page). */
export function subpageGroup(ctx: PrefsContext, title: string, specs: readonly SubpageSpec[]): Adw.PreferencesGroup {
    const g = new Adw.PreferencesGroup({title});
    const rows: Array<[Adw.ActionRow, SubpageSpec]> = [];
    for (const spec of specs) {
        const row = subpageRow(ctx, spec);
        g.add(row);
        rows.push([row, spec]);
    }
    addSearchProxies(g, rows);
    return g;
}
