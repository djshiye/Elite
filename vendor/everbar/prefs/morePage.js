// SPDX-License-Identifier: GPL-2.0-or-later
// The "More" page: the parts of Everbar, GNOME's overview, the two special buttons, saving
// and loading settings, and about.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';
import Pango from 'gi://Pango';

import {MAX_FILE_BYTES, applyBackup, makeBackup, readBackup, resetAll} from './backup.js';
import {partSettings, partSwitch} from './partSettings.js';
import {
    actionRow, addReset, colorRow, expanderRow, group, label, page, resetButton, sensitiveWhen, spinRow,
    switchRow, visibleWhen,
} from './rows.js';
import {PARTS, waitingGroup} from './waiting.js';

const HOMEPAGE = 'https://github.com/djshiye/Everbar';

const toast = (ctx, title) => ctx.window.add_toast(new Adw.Toast({title: GLib.markup_escape_text(title, -1)}));

function partsGroup(ctx, result) {
    const parts = group(result, 'Parts of Everbar', 'Each part works on its own. Switch off what you don’t need.');
    for (const part of PARTS)
        parts.add(partSwitch(ctx, part));
}

function pictureRow(ctx) {
    const {settings} = ctx;
    const key = 'show-apps-icon-file';
    const row = actionRow('Your own picture');
    const choose = new Gtk.Button({label: 'Choose…', valign: Gtk.Align.CENTER});
    label(choose, 'Choose a picture for the Show apps button');
    row.add_suffix(choose);
    row.activatable_widget = choose;
    const reset = resetButton('Your own picture', () => settings.reset(key));
    addReset(row, reset);
    ctx.watch([key], () => {
        const path = settings.get_string(key);
        row.subtitle = path ? GLib.path_get_basename(path) : 'The normal grid icon is used';
        reset.visible = path !== '';
    });
    choose.connect('clicked', () => {
        const filter = new Gtk.FileFilter({name: 'Pictures'});
        filter.add_mime_type('image/*');
        const filters = new Gio.ListStore({item_type: Gtk.FileFilter});
        filters.append(filter);
        const dialog = new Gtk.FileDialog({title: 'Choose a picture', filters});
        dialog.open(ctx.window, null, (_d, result) => {
            try {
                settings.set_string(key, dialog.open_finish(result).get_path() ?? '');
            } catch (e) {
                if (!e.matches(Gtk.DialogError, Gtk.DialogError.DISMISSED))
                    toast(ctx, 'That file couldn’t be opened');
            }
        });
    });
    return row;
}

function buttonsGroup(ctx, result) {
    const buttons = group(result, 'Show apps and show desktop buttons');
    const apps = expanderRow('Show apps button');
    apps.add_row(pictureRow(ctx));
    apps.add_row(spinRow(ctx, 'show-apps-icon-side-padding', 'Space at both sides', {subtitle: 'In pixels'}));
    apps.add_row(switchRow(ctx, 'show-apps-override-escape', 'Esc goes straight back to the desktop',
        'When you are in the grid of all apps'));
    buttons.add(apps);

    const desktop = expanderRow('Show desktop button');
    desktop.add_row(spinRow(ctx, 'showdesktop-button-width', 'Width', {subtitle: 'In pixels'}));
    desktop.add_row(switchRow(ctx, 'desktop-line-use-custom-color', 'Your own line colour'));
    desktop.add_row(visibleWhen(ctx, colorRow(ctx, 'desktop-line-custom-color', 'Line colour', {alpha: true}),
        ['desktop-line-use-custom-color'], s => s.get_boolean('desktop-line-use-custom-color')));
    desktop.add_row(switchRow(ctx, 'show-showdesktop-hover', 'Peek at the desktop by pointing at it'));
    for (const [key, title, step] of [
        ['show-showdesktop-delay', 'How long to point', 100], ['show-showdesktop-time', 'Fade time', 50],
    ]) {
        desktop.add_row(sensitiveWhen(ctx, spinRow(ctx, key, title, {subtitle: 'In milliseconds', step}),
            ['show-showdesktop-hover'], s => s.get_boolean('show-showdesktop-hover')));
    }
    buttons.add(desktop);
}

// ---- saving, loading, resetting -------------------------------------------

function sources(ctx) {
    const all = {bar: ctx.settings};
    for (const part of PARTS.slice(1)) {
        const settings = partSettings(ctx, part.id);
        if (settings)
            all[part.id] = settings;
    }
    return all;
}

function jsonFilters() {
    const filter = new Gtk.FileFilter({name: 'Everbar settings (.json)'});
    filter.add_suffix('json');
    const filters = new Gio.ListStore({item_type: Gtk.FileFilter});
    filters.append(filter);
    return filters;
}

function save(ctx) {
    const dialog = new Gtk.FileDialog({
        title: 'Save settings', initial_name: 'everbar-settings.json', filters: jsonFilters(),
    });
    dialog.save(ctx.window, null, (_d, result) => {
        try {
            const file = dialog.save_finish(result);
            file.replace_contents(new TextEncoder().encode(makeBackup(sources(ctx))), null, false,
                Gio.FileCreateFlags.REPLACE_DESTINATION, null);
            toast(ctx, 'Settings saved');
        } catch (e) {
            if (!e.matches(Gtk.DialogError, Gtk.DialogError.DISMISSED))
                toast(ctx, 'The settings couldn’t be saved there');
        }
    });
}

function ask(ctx, {heading, body, extra, responses, onResponse}) {
    const dialog = new Adw.AlertDialog({heading, body, content_width: 460});
    if (extra)
        dialog.extra_child = extra;
    dialog.add_response('cancel', 'Cancel');
    for (const [id, text, appearance] of responses) {
        dialog.add_response(id, text);
        dialog.set_response_appearance(id, appearance);
    }
    dialog.close_response = 'cancel';
    dialog.default_response = 'cancel';
    dialog.connect('response', (_d, response) => {
        if (response !== 'cancel')
            onResponse(response);
    });
    dialog.present(ctx.window);
}

/** Loads the text of a settings file, after asking. */
export function confirmLoad(ctx, text) {
    const all = sources(ctx);
    const backup = readBackup(text, all);
    if (!backup) {
        toast(ctx, 'That isn’t an Everbar settings file');
        return;
    }
    const notes = ['This replaces your current settings with the ones in the file.'];
    if (backup.skipped)
        notes.push(`Entries that don’t fit and will be left out: ${backup.skipped}.`);
    const responses = [['load', 'Load', Adw.ResponseAppearance.SUGGESTED]];
    let extra = null;
    if (backup.commands.length) {
        notes.push('The file also has menu items that run these commands. Only add them if you trust the file.');
        const list = new Gtk.Label({
            label: backup.commands.join('\n'), wrap: true, wrap_mode: Pango.WrapMode.WORD_CHAR, xalign: 0,
            css_classes: ['monospace'], margin_top: 12, margin_bottom: 12, margin_start: 12, margin_end: 12,
        });
        extra = new Gtk.ScrolledWindow({
            child: list, propagate_natural_height: true, max_content_height: 200,
            hscrollbar_policy: Gtk.PolicyType.NEVER, css_classes: ['card'],
        });
        responses.splice(0, 1, ['without', 'Load without them', Adw.ResponseAppearance.SUGGESTED],
            ['load', 'Load with them', Adw.ResponseAppearance.DEFAULT]);
    }
    ask(ctx, {
        heading: 'Load these settings?', body: notes.join('\n\n'), extra, responses,
        onResponse: response => {
            applyBackup(all, backup, response === 'load');
            toast(ctx, 'Settings loaded');
        },
    });
}

function load(ctx) {
    const dialog = new Gtk.FileDialog({title: 'Load settings', filters: jsonFilters()});
    dialog.open(ctx.window, null, (_d, result) => {
        try {
            const file = dialog.open_finish(result);
            const info = file.query_info('standard::size', Gio.FileQueryInfoFlags.NONE, null);
            if (info.get_size() > MAX_FILE_BYTES) {
                toast(ctx, 'That isn’t an Everbar settings file');
                return;
            }
            const [, contents] = file.load_contents(null);
            confirmLoad(ctx, new TextDecoder().decode(contents));
        } catch (e) {
            if (!e.matches?.(Gtk.DialogError, Gtk.DialogError.DISMISSED))
                toast(ctx, 'That file couldn’t be opened');
        }
    });
}

function buttonRow(title, subtitle, buttonText, onClick, classes = []) {
    const row = actionRow(title, subtitle);
    const button = new Gtk.Button({label: buttonText, valign: Gtk.Align.CENTER, css_classes: classes});
    label(button, `${buttonText.replace('…', '')}: ${title}`);
    button.connect('clicked', onClick);
    row.add_suffix(button);
    row.activatable_widget = button;
    return row;
}

function yoursGroup(ctx, result) {
    const yours = group(result, 'Your settings');
    yours.add(buttonRow('Save to a file', 'Keep a copy, or take it to another computer', 'Save…', () => save(ctx)));
    yours.add(buttonRow('Load from a file', 'Use settings you saved before', 'Load…', () => load(ctx)));
    yours.add(buttonRow('Back to defaults', 'Undo every change you made here', 'Reset…', () => ask(ctx, {
        heading: 'Reset all settings?',
        body: 'Every Everbar setting goes back to how it was at the start, including your menu items.',
        responses: [['reset', 'Reset everything', Adw.ResponseAppearance.DESTRUCTIVE]],
        onResponse: () => {
            resetAll(sources(ctx));
            toast(ctx, 'All settings are back to their defaults');
        },
    }), ['destructive-action']));
}

export function morePage(ctx) {
    const result = page('More', 'view-more-horizontal-symbolic', 'more');
    result.add(waitingGroup(ctx));
    partsGroup(ctx, result);

    const overview = group(result, 'Overview and GNOME', 'The overview is the screen with all your windows.');
    overview.add(switchRow(ctx, 'hide-overview-on-startup', 'Start on the desktop', 'Skip the overview when you log in'));
    overview.add(switchRow(ctx, 'overview-click-to-exit', 'Click empty space to close the overview'));
    const gnome = expanderRow('GNOME’s own parts');
    gnome.add_row(switchRow(ctx, 'stockgs-keep-dash', 'Keep GNOME’s dock in the overview'));
    gnome.add_row(switchRow(ctx, 'stockgs-keep-top-panel', 'Keep GNOME’s top bar too'));
    gnome.add_row(switchRow(ctx, 'stockgs-panelbtn-click-only', 'Open menus only with a click',
        'Moving the pointer to the next button doesn’t open its menu'));
    gnome.add_row(switchRow(ctx, 'stockgs-force-hotcorner', 'Keep the hot corner',
        'The top corner of the main screen opens the overview'));
    overview.add(gnome);

    buttonsGroup(ctx, result);
    yoursGroup(ctx, result);

    const about = group(result, 'About');
    const version = actionRow('Everbar', 'One bar for your apps, windows and system menus');
    version.add_suffix(new Gtk.Label({
        label: `Version ${ctx.metadata['version-name'] ?? ctx.metadata.version ?? ''}`, css_classes: ['dim-label'],
    }));
    about.add(version);
    about.add(buttonRow('Website', HOMEPAGE, 'Open', () => {
        new Gtk.UriLauncher({uri: HOMEPAGE}).launch(ctx.window, null, null);
    }));
    about.add(actionRow('Licence', 'Free software: GPL-2.0-or-later'));
    return result;
}
