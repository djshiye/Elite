// SPDX-License-Identifier: GPL-2.0-or-later
// Window memory's settings: what comes back when an app opens, and the apps that do it differently.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {OPTIONS, isOwnRule, parsePlaces, parseRules, placesText, readName, renameRule, rulesText} from '../window-memory/rules.js';
import {askForRule} from './ruleDialog.js';
import {actionRow, choiceRow, group, label, page, sensitiveWhen, subpage, switchRow} from './rows.js';
import {shortcutRow} from './shortcutRow.js';

const TITLES = {
    'restore-size': 'Size',
    'restore-position': 'Place and screen',
    'restore-maximized': 'Maximised',
    'restore-workspace': 'Workspace',
    'switch-to-workspace': 'Go to that workspace',
    'restore-minimized': 'Minimised',
    'restore-above': 'Always on top',
    'restore-sticky': 'On every workspace',
    'avoid-overlap': 'Step aside for other windows',
    'center-new': 'Start in the middle of the screen',
    'locked': 'Keep the saved places as they are',
};

/** The app with this WM_CLASS among the installed ones, or null. */
function findApp(name, installed) {
    const id = name.toLowerCase();
    return installed.find(app => app.get_id()?.toLowerCase() === `${id}.desktop`) ??
        installed.find(app => app.get_startup_wm_class?.()?.toLowerCase() === id) ?? null;
}

function button(text, onClick, classes = []) {
    const result = new Gtk.Button({label: text, valign: Gtk.Align.CENTER, css_classes: classes});
    result.connect('clicked', onClick);
    return result;
}

const readRules = settings => parseRules(settings.get_string('per-app-rules'));
const readPlaces = settings => parsePlaces(settings.get_string('saved-states'));
const writeRules = (settings, rules) => settings.set_string('per-app-rules', rulesText(rules));
const writePlaces = (settings, places) => settings.set_string('saved-states', placesText(places));

const toast = (ctx, title) => ctx.window.add_toast(new Adw.Toast({title, use_markup: false}));

/** Asks the extension for something, as this window can't see a person's windows. The answer is how many it did. */
function request(ctx, text, answer) {
    ctx.answer = answer;
    ctx.settings.set_string('request', text);
}

function listenForAnswers(ctx) {
    ctx.watch(['request'], () => {
        const [, count] = ctx.settings.get_string('request').match(/^done:(\d+)$/) ?? [];
        if (count === undefined || !ctx.answer)
            return;
        ctx.settings.reset('request');
        toast(ctx, ctx.answer(Number(count)));
        ctx.answer = null;
    });
}

const KINDS = {
    'app true': 'Apps whose name fits this search pattern',
    'title false': 'Windows with this title',
    'title true': 'Windows whose title fits this search pattern',
};

/** One app or rule: a switch for all of it, and folded out what it does differently. */
function appRow(ctx, name, app, remove) {
    const {settings} = ctx;
    const {by, isPattern, text} = readName(name);
    const kind = KINDS[`${by} ${isPattern}`] ?? '';
    const title = app?.get_display_name() ?? text;
    const row = new Adw.ExpanderRow({title, use_markup: false});
    const icon = app?.get_icon() ?? new Gio.ThemedIcon({name: isPattern ? 'edit-find-symbolic'
        : by === 'title' ? 'window-symbolic' : 'application-x-executable'});
    row.add_prefix(new Gtk.Image(kind ? {gicon: icon, pixel_size: 16, margin_start: 8, margin_end: 8} : {gicon: icon, pixel_size: 32}));
    const read = () => readRules(settings).get(name) ?? {};
    const write = (key, value) => {
        const rules = readRules(settings);
        const rule = {...rules.get(name), [key]: value};
        if (value === undefined)
            delete rule[key];
        if (kind || Object.keys(rule).length)
            rules.set(name, rule);
        else
            rules.delete(name);
        writeRules(settings, rules);
    };
    const isOn = rules => rules.has(name) ? rules.get(name).enabled !== false : !settings.get_boolean('only-rules');

    const takesPart = new Gtk.Switch({valign: Gtk.Align.CENTER});
    label(takesPart, `Remember the windows of ${title}`);
    row.add_suffix(takesPart);
    takesPart.connect('notify::active', () => {
        if (takesPart.active !== isOn(readRules(settings)))
            write('enabled', !takesPart.active ? false : settings.get_boolean('only-rules') || undefined);
    });
    const choices = OPTIONS.map(key => {
        const {row: choice, set} = choiceRow({title: TITLES[key]}, value => write(key, value ?? undefined));
        row.add_row(choice);
        return [key, choice, set];
    });
    const forgetPlaces = () => {
        const places = readPlaces(settings);
        if (places.delete(name))
            writePlaces(settings, places);
    };
    const saved = new Adw.ActionRow({title: 'Its saved places'});
    const save = button('Save now', () => request(ctx, `save:${name}`,
        count => count ? 'Saved where it is now' : 'None of its windows is open'));
    save.tooltip_text = 'Save where its open windows are now, also when its places are kept as they are';
    const forget = button('Forget', forgetPlaces);
    // Places are kept under the app's own name when a rule is about apps.
    if (!kind || by === 'title')
        saved.add_suffix(forget);
    saved.add_suffix(save);
    row.add_row(saved);
    if (kind) {
        const rule = actionRow('What it goes by', kind);
        rule.add_suffix(button('Change…', () => askForRule(ctx, name, next => {
            const rules = readRules(settings);
            const places = readPlaces(settings);
            if (!renameRule(rules, places, name, next)) {
                toast(ctx, 'There is already a rule for that');
                return;
            }
            writePlaces(settings, places);
            writeRules(settings, rules);
        })));
        rule.add_suffix(button('Remove', () => {
            const rules = readRules(settings);
            rules.delete(name);
            writeRules(settings, rules);
            forgetPlaces();
        }, ['destructive-action']));
        row.add_row(rule);
    }

    ctx.watch(['per-app-rules', 'only-rules', ...OPTIONS], () => {
        const rules = readRules(settings);
        if (kind && !rules.has(name)) {
            remove();
            return;
        }
        const rule = rules.get(name) ?? {};
        takesPart.active = isOn(rules);
        save.sensitive = takesPart.active;
        for (const [key, choice, set] of choices) {
            const usual = settings.get_boolean(key) ? 'As above: yes' : 'As above: no';
            set(rule[key] ?? null, [[null, usual], [true, 'Yes'], [false, 'No']]);
            choice.sensitive = takesPart.active;
        }
        const own = Object.keys(rule).filter(key => key !== 'enabled').length;
        row.subtitle = [kind, !takesPart.active ? 'Left alone' : own ? 'Has its own settings' : ''].filter(Boolean).join(' · ');
    });
    ctx.watch(['saved-states'], () => {
        forget.sensitive = readPlaces(settings).has(name);
    });
    return row;
}

function appsGroup(ctx, result) {
    const {settings} = ctx;
    const apps = group(result, 'Your apps and rules',
        'Apps show up here once their windows have a saved place. A rule can also go by a window’s title.');
    const installed = Gio.AppInfo.get_all();
    const forgetAll = button('Forget all places', () => settings.reset('saved-states'), ['flat']);
    const add = button('Add…', () => askForRule(ctx, null, name => {
        const rules = readRules(settings);
        if (!rules.has(name))
            writeRules(settings, rules.set(name, isOwnRule(name) ? {} : {enabled: true}));
        rows.get(name).expanded = true;
    }), ['flat']);
    label(add, 'Add an app or a rule');
    add.tooltip_text = 'Add an app or a rule';
    apps.header_suffix = new Gtk.Box({spacing: 6});
    apps.header_suffix.append(forgetAll);
    apps.header_suffix.append(add);
    const nothing = new Adw.ActionRow({title: 'No places saved yet', css_classes: ['dim-label']});
    apps.add(nothing);
    const rows = new Map();
    ctx.watch(['saved-states', 'per-app-rules'], () => {
        const places = readPlaces(settings);
        const rules = readRules(settings);
        // Places under a title without its rule are on their way out.
        const names = [...new Set([...places.keys(), ...rules.keys()])].filter(name => !isOwnRule(name) || rules.has(name));
        forgetAll.sensitive = places.size > 0;
        // An app's row stays while the window is open, so nothing jumps when it has nothing of its own any more.
        const fresh = names.filter(name => !rows.has(name)).map(name => [name, isOwnRule(name) ? null : findApp(name, installed)]);
        const shownName = ([name, app]) => app?.get_display_name() ?? readName(name).text;
        for (const [name, app] of fresh.sort((a, b) => shownName(a).localeCompare(shownName(b)))) {
            const remove = () => {
                const row = rows.get(name);
                rows.delete(name);
                if (row)
                    apps.remove(row);
                nothing.visible = rows.size === 0;
            };
            const row = appRow(ctx, name, app, remove);
            rows.set(name, row);
            apps.add(row);
        }
        nothing.visible = rows.size === 0;
    });
    return rows;
}

/** The page, with show(name) to fold out what is set for an app or a rule. */
export function windowsPage(ctx) {
    const {settings} = ctx;
    const result = page('What comes back', 'preferences-system-windows-symbolic', 'windows');
    const row = (key, subtitle) => switchRow(ctx, key, TITLES[key], subtitle);
    listenForAnswers(ctx);

    const now = group(result);
    const restore = actionRow('Put all windows back', 'Every open window with a saved place goes there');
    const go = button('Put back', () => request(ctx, 'restore', count => !count ? 'No open window has a saved place'
        : count === 1 ? 'One window is in its place' : `${count} windows are in their places`));
    restore.add_suffix(go);
    restore.activatable_widget = go;
    ctx.watch(['paused'], () => {
        restore.sensitive = !settings.get_boolean('paused');
    });
    now.add(restore);
    now.add(shortcutRow(ctx, 'restore-all-shortcut', 'Shortcut to put them back'));
    now.add(switchRow(ctx, 'paused', 'Pause', 'Nothing is put back or saved until you switch this off'));

    const back = group(result, 'When an app opens, bring back', 'As you left its windows.');
    back.add(row('restore-size'));
    back.add(row('restore-position'));
    back.add(row('restore-maximized'));
    back.add(row('restore-workspace'));
    back.add(sensitiveWhen(ctx, row('switch-to-workspace', 'Otherwise the window opens there out of sight'),
        ['restore-workspace'], s => s.get_boolean('restore-workspace')));
    back.add(row('restore-minimized'));
    back.add(row('restore-above'));
    back.add(row('restore-sticky'));

    const how = group(result, 'How');
    const place = s => s.get_boolean('restore-position');
    how.add(sensitiveWhen(ctx, row('avoid-overlap', 'When a window is already in that place'), ['restore-position'], place));
    how.add(sensitiveWhen(ctx, row('center-new', 'When a window has no saved place yet'), ['restore-position'], place));
    how.add(row('locked', 'Moving a window no longer changes where it opens'));
    how.add(switchRow(ctx, 'only-rules', 'Only for the apps I choose', 'Everything that isn’t in the list below is left alone'));

    const where = group(result, 'Within reach');
    where.add(switchRow(ctx, 'show-in-window-menu', 'In a window’s menu', 'Right-click a title bar to set up that window'));
    where.add(switchRow(ctx, 'show-in-quick-settings', 'In Quick Settings', 'A switch to pause it, and a button to put all windows back'));

    const rows = appsGroup(ctx, result);
    const shown = subpage('What comes back', result);
    shown.showRule = name => {
        const row = rows.get(name);
        if (!row)
            return;
        row.expanded = true;
        // Once it is folded out, or there is nothing to scroll to.
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
            row.grab_focus();
            const view = row.get_ancestor(Gtk.ScrolledWindow);
            const [isThere, bounds] = row.compute_bounds(view);
            if (isThere)
                view.vadjustment.value += bounds.origin.y - 48;
            return GLib.SOURCE_REMOVE;
        });
    };
    return shown;
}
