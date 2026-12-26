// SPDX-License-Identifier: GPL-2.0-or-later
// The commands, the menus that offer them, and the few small windows they need.
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

import {copyFiles, hasFiles, pasteFiles} from './clipboard.js';
import * as files from './files.js';
import {nameProblem, stemLength} from './names.js';
import * as open from './open.js';

export class Actions {
    /** `busy(promise)` keeps the program running until the work is done. */
    constructor(canvas, settings, model, window, toasts, uuid, busy) {
        Object.assign(this, {canvas, settings, model, window, toasts, uuid, busy});
        this._renameNext = null;
        this._group = new Gio.SimpleActionGroup();
        canvas.widget.insert_action_group('desk', this._group);
    }

    fail(text) {
        this.toasts.add_toast(new Adw.Toast({title: GLib.markup_escape_text(text, -1), timeout: 6}));
    }

    _report(problems) {
        if (problems.length)
            this.fail(problems.length > 1 ? `${problems[0]} (and ${problems.length - 1} more)` : problems[0]);
    }

    /** Runs file work: errors in plain words, and a fresh look at the folder afterwards. */
    _work(promise, what) {
        this.busy(promise.then(problems => this._report(problems ?? []))
            .catch(e => this.fail(`${what}: ${files.reason(e)}`))
            .finally(() => this.model.queue()));
    }

    // ---- what the commands do ----------------------------------------------

    open(ids) {
        const items = ids.map(id => this.canvas.items.get(id)).filter(item => item);
        for (const item of items) {
            open.openItem(item).then(result => {
                if (result === 'untrusted')
                    this._explain(item);
            }).catch(e => this.fail(`Couldn’t open “${item.label}”: ${files.reason(e)}`));
        }
    }

    _explain(item) {
        const dialog = new Adw.AlertDialog({
            heading: 'This launcher isn’t allowed to start yet',
            body: item.canTrust
                ? 'A launcher can run any program. If you know where it came from, right-click it and choose “Allow Launching”.'
                : 'It is a link or a shortcut to a launcher, and those are never started from the desktop.',
        });
        dialog.add_response('close', 'Close');
        dialog.present(this.window);
    }

    _realFiles() {
        return this.canvas.selected().filter(item => !item.special).map(item => item.file);
    }

    copy(isCut) {
        const list = this._realFiles();
        if (list.length)
            copyFiles(this.window.get_clipboard(), list, isCut);
    }

    paste() {
        if (!this.model.folder)
            return;
        const clipboard = this.window.get_clipboard();
        this.busy(pasteFiles(clipboard).then(({files: list, isCut}) => {
            if (!list.length)
                return;
            // What was cut can be pasted once.
            if (isCut)
                clipboard.set_content(null);
            this.transfer(list, this.model.folder, isCut);
        }).catch(e => this.fail(`Couldn’t paste: ${files.reason(e)}`)));
    }

    /** Copies or moves into `folder`; with `cell`, what arrives on the desktop goes there. */
    transfer(list, folder, isMove, cell = null) {
        const onDesktop = this.model.folder?.equal(folder);
        let next = cell;
        this._work(files.transfer(list, folder, isMove, (_source, name) => {
            if (onDesktop && next) {
                this.canvas.wanted.set(name, next);
                next = null;
            }
        }), isMove ? 'Couldn’t move the files' : 'Couldn’t copy the files');
    }

    trashFiles(list) {
        if (list.length)
            this._work(files.trash(list), 'Couldn’t move to the trash');
    }

    trash() {
        const list = this._realFiles();
        if (!list.length && this.canvas.selection.size)
            this.fail('Home and Trash can’t be moved to the trash.');
        this.trashFiles(list);
    }

    newFolder() {
        if (!this.model.folder)
            return;
        this._work(files.newFolder(this.model.folder, 'New Folder').then(name => {
            this._renameNext = name;
        }), 'Couldn’t make a folder');
    }

    /** Called after every change: a folder just made gets its name asked. */
    updated() {
        const name = this._renameNext;
        if (!name || !this.canvas.iconOf(name))
            return;
        this._renameNext = null;
        this.canvas.select([name]);
        this.canvas.cursor = this.canvas.anchor = name;
        // Once it has been placed.
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, 50, () => {
            this.rename();
            return GLib.SOURCE_REMOVE;
        });
    }

    _popover(popover, rect) {
        popover.set_parent(this.canvas.widget);
        popover.set_pointing_to(new Gdk.Rectangle({
            x: Math.round(rect.x), y: Math.round(rect.y), width: Math.max(1, Math.round(rect.width)),
            height: Math.max(1, Math.round(rect.height)),
        }));
        popover.connect('closed', () => GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            popover.unparent();
            this.canvas.widget.grab_focus();
            return GLib.SOURCE_REMOVE;
        }));
        popover.popup();
    }

    rename() {
        const items = this.canvas.selected();
        const item = items.find(i => i.id === this.canvas.cursor) ?? items[0];
        if (!item)
            return;
        if (item.special) {
            this.fail('Home and Trash can’t be renamed.');
            return;
        }
        this.canvas.reveal(item.id);
        const old = item.file.get_basename();
        const entry = new Gtk.Entry({text: old, width_chars: 24});
        const problem = new Gtk.Label({css_classes: ['error'], wrap: true, max_width_chars: 30, visible: false, xalign: 0});
        const button = new Gtk.Button({label: 'Rename', css_classes: ['suggested-action']});
        const row = new Gtk.Box({spacing: 6});
        row.append(entry);
        row.append(button);
        const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 6, css_classes: ['rename']});
        box.append(new Gtk.Label({label: item.isFolder ? 'Folder name' : 'File name', xalign: 0, css_classes: ['heading']}));
        box.append(row);
        box.append(problem);
        const popover = new Gtk.Popover({child: box});

        const check = () => {
            const text = entry.text === old ? '' : nameProblem(entry.text,
                name => this.model.folder.get_child(name).query_file_type(Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, null) !== Gio.FileType.UNKNOWN);
            problem.label = text;
            problem.visible = !!text;
            button.sensitive = !text;
            if (text)
                entry.add_css_class('error');
            else
                entry.remove_css_class('error');
            return !text;
        };
        const apply = () => {
            const name = entry.text;
            if (!check())
                return;
            popover.popdown();
            if (name === old)
                return;
            this._work(files.rename(item.file, name).then(() => {
                this.model.renamed(old, name);
                this.canvas.selection = new Set([name]);
                this.canvas.cursor = this.canvas.anchor = name;
            }), `Couldn’t rename “${old}”`);
        };
        entry.connect('changed', check);
        entry.connect('activate', apply);
        button.connect('clicked', apply);
        this._popover(popover, this.canvas.rectOf(item.id));
        entry.grab_focus();
        entry.select_region(0, stemLength(old, item.isFolder));
    }

    _openWith() {
        const items = this.canvas.selected();
        const type = items[0].contentType;
        const recommended = Gio.AppInfo.get_recommended_for_type(type);
        const ids = new Set(recommended.map(app => app.get_id()));
        const others = Gio.AppInfo.get_all().filter(app => app.should_show() && !ids.has(app.get_id()))
            .sort((a, b) => a.get_display_name().localeCompare(b.get_display_name()));
        const dialog = new Adw.Dialog({title: 'Open With', content_width: 420, content_height: 520});
        const page = new Adw.PreferencesPage();
        for (const [title, apps] of [['Recommended', recommended], ['Other apps', others]]) {
            if (!apps.length)
                continue;
            const group = new Adw.PreferencesGroup({title});
            for (const app of apps) {
                const row = new Adw.ActionRow({title: app.get_display_name(), activatable: true, use_markup: false});
                row.add_prefix(new Gtk.Image({gicon: app.get_icon(), pixel_size: 32}));
                row.connect('activated', () => {
                    dialog.close();
                    try {
                        open.openWith(app, items.map(i => i.file));
                    } catch (e) {
                        this.fail(`Couldn’t open with ${app.get_display_name()}: ${files.reason(e)}`);
                    }
                });
                group.add(row);
            }
            page.add(group);
        }
        const view = new Adw.ToolbarView({content: page});
        view.add_top_bar(new Adw.HeaderBar());
        dialog.child = view;
        dialog.present(this.window);
    }

    // ---- menus -------------------------------------------------------------

    _add(name, run, enabled = true) {
        const action = new Gio.SimpleAction({name, enabled});
        action.connect('activate', () => {
            try {
                run();
            } catch (e) {
                this.fail(`That didn’t work: ${files.reason(e)}`);
            }
        });
        this._group.add_action(action);
        return `desk.${name}`;
    }

    _itemMenu() {
        const items = this.canvas.selected();
        const real = items.filter(item => !item.special);
        const menu = new Gio.Menu();
        const section = () => {
            const part = new Gio.Menu();
            menu.append_section(null, part);
            return part;
        };
        const first = section();
        first.append('Open', this._add('open', () => this.open([...this.canvas.selection])));
        if (real.length === items.length && !items.some(i => i.isFolder))
            first.append('Open With…', this._add('open-with', () => this._openWith()));
        if (items.length === 1 && items[0].canTrust && !items[0].isTrusted) {
            first.append('Allow Launching', this._add('allow', () => {
                this._work(open.allowLaunching(items[0]), 'Couldn’t allow launching');
            }));
        }
        if (real.length) {
            const second = section();
            second.append('Cut', this._add('cut', () => this.copy(true)));
            second.append('Copy', this._add('copy', () => this.copy(false)));
            const third = section();
            if (items.length === 1)
                third.append('Rename…', this._add('rename', () => this.rename()));
            third.append('Move to Trash', this._add('trash', () => this.trash()));
        }
        section().append('Properties', this._add('properties',
            () => open.showProperties(items.map(i => i.file), text => this.fail(text))));
        return menu;
    }

    _emptyMenu() {
        const menu = new Gio.Menu();
        const section = () => {
            const part = new Gio.Menu();
            menu.append_section(null, part);
            return part;
        };
        const {folder} = this.model;
        const first = section();
        first.append('New Folder', this._add('new-folder', () => this.newFolder(), !!folder));
        first.append('Paste', this._add('paste', () => this.paste(), !!folder && hasFiles(this.window.get_clipboard())));
        const second = section();
        second.append('Select All', this._add('select-all', () => this.canvas.select(this.canvas.cells.keys())));
        const arrange = new Gio.Menu();
        for (const [by, label] of [['name', 'By Name'], ['type', 'By Type'], ['modified', 'By Date Changed']]) {
            arrange.append(label, this._add(`arrange-${by}`, () => {
                this.settings.set_string('sort-by', by);
                this.canvas.arrange();
            }));
        }
        second.append_submenu('Arrange Icons', arrange);
        const third = section();
        if (folder) {
            third.append('Show Desktop Folder in Files', this._add('show', () => {
                open.openFolder(folder).catch(e => this.fail(`Couldn’t open the folder: ${files.reason(e)}`));
            }));
            if (open.terminal(folder))
                third.append('Open in Terminal', this._add('terminal', () => open.openTerminal(folder)));
        }
        const last = section();
        last.append('Change Background…', this._add('background',
            () => open.openSettingsPanel('gnome-background-panel.desktop')));
        last.append('Display Settings', this._add('display', () => open.openSettingsPanel('gnome-display-panel.desktop')));
        last.append('Desktop Icon Settings', this._add('preferences',
            () => open.openPreferences(this.uuid, text => this.fail(text))));
        return menu;
    }

    menu(id, x, y) {
        const popover = Gtk.PopoverMenu.new_from_model(id ? this._itemMenu() : this._emptyMenu());
        popover.has_arrow = false;
        popover.halign = Gtk.Align.START;
        this._popover(popover, {x, y, width: 1, height: 1});
    }
}
