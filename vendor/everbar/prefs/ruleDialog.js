// SPDX-License-Identifier: GPL-2.0-or-later
// Asks what a rule of window memory goes by: an app or a window's title, as it is or as a search pattern.
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {isPattern as isGoodPattern} from '../window-memory/patterns.js';
import {MAX_TEXT, makeName, readName} from '../window-memory/rules.js';
import {choiceRow} from './rows.js';

/** The name that an app most likely gives its windows. */
const windowName = app => app.get_startup_wm_class?.() || app.get_id().replace(/\.desktop$/, '');

/** `name` is the rule to change, or null for a new one. done(name) gets what the person made. */
export function askForRule(ctx, name, done) {
    const start = name ? readName(name) : {by: 'app', isPattern: false, text: ''};
    let {by} = start;
    let picked = false;
    const text = new Adw.EntryRow({text: start.text, activates_default: true});
    const pattern = new Adw.SwitchRow({
        title: 'Search pattern', subtitle: 'A regular expression, such as ^Inbox', active: start.isPattern, use_markup: false,
    });
    const kind = choiceRow({title: 'Goes by'}, value => {
        by = value;
        check();
    });
    const apps = Gio.AppInfo.get_all().filter(app => app.should_show() && app.get_id())
        .sort((a, b) => a.get_display_name().localeCompare(b.get_display_name()));
    const app = choiceRow({title: 'Your apps'}, index => {
        picked = true;
        text.text = index === null ? '' : windowName(apps[index]);
        picked = false;
    });
    app.row.enable_search = true;
    app.row.expression = Gtk.PropertyExpression.new(Gtk.StringObject.$gtype, null, 'string');
    app.set(null, [[null, 'Choose…'], ...apps.map((a, i) => [i, a.get_display_name()])]);
    const list = new Gtk.ListBox({selection_mode: Gtk.SelectionMode.NONE, css_classes: ['boxed-list']});
    [kind.row, app.row, text, pattern].forEach(row => list.append(row));
    const problem = new Gtk.Label({css_classes: ['error'], wrap: true, visible: false});
    const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 12});
    box.append(list);
    box.append(problem);

    const dialog = new Adw.AlertDialog({
        heading: name ? 'Change this rule' : 'Add an app or a rule',
        body: 'Give some windows settings and places of their own, or leave them alone.', extra_child: box, content_width: 460,
    });
    dialog.add_response('cancel', 'Cancel');
    dialog.add_response('save', name ? 'Save' : 'Add');
    dialog.set_response_appearance('save', Adw.ResponseAppearance.SUGGESTED);
    dialog.default_response = 'save';
    dialog.close_response = 'cancel';
    function check() {
        const value = text.text.trim();
        const isBad = pattern.active && value !== '' && !isGoodPattern(value);
        app.row.visible = by === 'app' && !pattern.active;
        text.title = pattern.active ? 'Pattern' : by === 'app' ? 'Name the app gives its windows' : 'Title of the window';
        problem.visible = isBad || value.length > MAX_TEXT;
        problem.label = isBad ? 'This search pattern isn’t complete yet.' : `At most ${MAX_TEXT} characters.`;
        dialog.set_response_enabled('save', value !== '' && !problem.visible);
    }
    text.connect('changed', () => {
        if (!picked)
            app.set(null);
        check();
    });
    pattern.connect('notify::active', check);
    kind.set(by, [['app', 'App'], ['title', 'Window title']]);
    check();
    dialog.connect('response', (_d, response) => {
        if (response === 'save')
            done(makeName({by, isPattern: pattern.active, text: text.text}));
    });
    dialog.present(ctx.window);
}
