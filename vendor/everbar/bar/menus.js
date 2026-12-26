// SPDX-License-Identifier: GPL-2.0-or-later
// The menus: right-click on an app, on the bar, and on the Show Apps button.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {AppMenu} from 'resource:///org/gnome/shell/ui/appMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Util from 'resource:///org/gnome/shell/misc/util.js';
import {ngettext} from 'resource:///org/gnome/shell/extensions/extension.js';

import {parseMenuEntries} from '../shared/model.js';
import {gnomeSettings} from '../shared/settings.js';
import {closeWindows} from './actions.js';

const SIDES = {TOP: St.Side.TOP, BOTTOM: St.Side.BOTTOM, LEFT: St.Side.LEFT, RIGHT: St.Side.RIGHT};

/** GNOME's app menu, with "Quit" for just the windows this button stands for. */
class AppItemsMenu extends AppMenu {
    constructor(button, side) {
        super(button, side, {favoritesSection: true, showSingleWindows: true});
        this._button = button;
        this.setApp(button.app);
        this._quitItem.destroy();
        this._closeItem = this.addAction('', () => closeWindows(button.windows));
        this._closeAllItem = this.addAction('', () => closeWindows(this._allWindows()));
        // GNOME updates "its" quit item when the app starts or stops.
        this._quitItem = this._closeItem;
    }

    _allWindows() {
        // On every screen and workspace, also where the bar shows only the windows that are here.
        return this._button.app.get_windows().filter(w => !w.skip_taskbar);
    }

    _updateQuitItem() {
        if (!this._closeAllItem)
            return;
        const mine = this._button.windows.length, all = this._allWindows().length;
        const text = n => (n > 1 ? ngettext('Quit %d Window', 'Quit %d Windows', n).format(n) : _('Quit'));
        this._closeItem.visible = mine > 0;
        this._closeItem.label.text = text(mine);
        this._closeAllItem.visible = all > Math.max(1, mine);
        this._closeAllItem.label.text = text(all);
    }

    _updateDetailsVisibility() {
        super._updateDetailsVisibility();
        if (this._button && !this._button.options.get('secondarymenu-contains-showdetails'))
            this._detailsItem.visible = false;
    }

    open(params) {
        this._updateQuitItem();
        this._updateDetailsVisibility();
        return super.open(params);
    }
}

export class TaskMenu {
    constructor(button, manager) {
        this._button = button;
        this._manager = manager;
        this._menu = null;
    }

    get isOpen() {
        return this._menu?.isOpen ?? false;
    }

    openFor(button) {
        const {view, options} = button;
        const side = SIDES[view.edge];
        if (!this._menu) {
            this._menu = options.get('secondarymenu-contains-appmenu')
                ? new AppItemsMenu(button, side) : new PopupMenu.PopupMenu(button, 0.5, side);
            if (!options.get('secondarymenu-contains-appmenu')) {
                this._menu.addAction(_('Quit'), () => closeWindows(button.windows));
                this._menu.actor.add_style_class_name('app-menu');
            }
            this._menu.actor.hide();
            Main.uiGroup.add_child(this._menu.actor);
            this._manager.addMenu(this._menu);
            this._menu.connect('open-state-changed', (_m, open) => {
                button[open ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('active');
                view.hiding.menuChanged();
                if (!open)
                    button.emit('menu-state-changed', false);
            });
            Main.overview.connectObject('hiding', () => this._menu?.close({animate: false}), button);
        }
        this._menu.open();
    }

    // What GNOME's AppMenu asks its menu for when it opens it from the keyboard.
    get actor() {
        return this._menu?.actor;
    }

    close(params) {
        this._menu?.close(params);
    }

    destroy() {
        this._menu?.destroy();
        this._menu = null;
    }
}

/** Starts `command` the way a person typed it, without a shell in between. */
function run(command) {
    try {
        const [, argv] = GLib.shell_parse_argv(command);
        Util.spawn(argv);
    } catch (e) {
        Main.notifyError(_('Execution of “%s” failed:').format(command), e.message);
    }
}

const TERMINALS = ['org.gnome.Ptyxis', 'org.gnome.Console', 'org.gnome.Terminal', 'com.mitchellh.ghostty', 'kitty', 'Alacritty'];

function openTerminal(bar) {
    const app = TERMINALS.map(id => bar.apps.lookup(`${id}.desktop`)).find(Boolean);
    const command = gnomeSettings('org.gnome.desktop.default-applications.terminal')?.get_string('exec');
    if (command && GLib.find_program_in_path(command.split(' ')[0]))
        run(command);
    else
        app?.open_new_window(-1);
}

function addCommand(menu, bar, title, command) {
    if (!title || !command)
        return;
    if (command === 'TERMINALSETTINGS') {
        menu.addAction(title, () => openTerminal(bar));
        return;
    }
    // Programs that aren't installed don't get an item that does nothing.
    let program = '';
    try {
        [program] = GLib.shell_parse_argv(command)[1];
    } catch {}
    if (program && GLib.find_program_in_path(program))
        menu.addAction(title, () => run(command));
}

const separator = menu => menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

class OwnMenu {
    constructor(view, source, fill) {
        const {bar} = view;
        this.menu = new PopupMenu.PopupMenu(source, 0.5, SIDES[view.edge]);
        this.menu.actor.add_style_class_name('panel-menu everbar-menu');
        this.menu.actor.hide();
        Main.uiGroup.add_child(this.menu.actor);
        this._manager = new PopupMenu.PopupMenuManager(view.panel);
        this._manager.addMenu(this.menu);
        fill(this.menu, bar);
        this.menu.connect('open-state-changed', (_m, open) => {
            view.hiding.menuChanged(open ? this.menu : null);
            if (!open)
                view.bar.scope.timeout(400, () => this.destroy());
        });
        this.view = view;
        view.bar.openMenus.add(this);
    }

    open() {
        this.view.bar.previews.close(true);
        this.menu.open();
    }

    openAt(x, y) {
        const {edge, rect} = this.view;
        // From the bar's edge, not from the middle of it.
        const point = {
            TOP: [x, rect.y + rect.height], BOTTOM: [x, rect.y], LEFT: [rect.x + rect.width, y], RIGHT: [rect.x, y],
        }[edge];
        Main.layoutManager.setDummyCursorGeometry(point[0], point[1], 0, 0);
        this.open();
    }

    destroy() {
        this.view.bar.openMenus.delete(this);
        this.menu?.destroy();
        this.menu = null;
    }
}

function lockItem(menu, bar) {
    const locked = bar.options.get('taskbar-locked');
    menu.addAction(locked ? _('Unlock Taskbar') : _('Lock Taskbar'),
        () => bar.options.settings.set_boolean('taskbar-locked', !locked));
}

const entries = bar => parseMenuEntries(bar.options.get('context-menu-entries'));

/** Right-click on an empty part of the bar. */
export function barMenu(view) {
    return new OwnMenu(view, Main.layoutManager.dummyCursor, (menu, bar) => {
        for (const {title, cmd} of entries(bar))
            addCommand(menu, bar, title, cmd);
        separator(menu);
        menu.addAction(bar.actions.desktopShown ? _('Restore Windows') : _('Show Desktop'), () => bar.actions.toggleDesktop());
        lockItem(menu, bar);
        separator(menu);
        addCommand(menu, bar, _('Settings'), 'gnome-control-center');
        menu.addAction(_('Everbar Settings'), () => bar.host.openPreferences());
    });
}

/** Right-click on Show Apps. */
export function showAppsMenu(view, source) {
    return new OwnMenu(view, source, (menu, bar) => {
        addCommand(menu, bar, _('Power'), 'gnome-control-center power');
        addCommand(menu, bar, _('Displays'), 'gnome-control-center display');
        addCommand(menu, bar, _('System'), 'gnome-control-center system');
        addCommand(menu, bar, _('Disks'), 'gnome-disks');
        addCommand(menu, bar, _('Logs'), 'gnome-logs');
        const titles = bar.options.get('show-apps-button-context-menu-titles');
        const commands = bar.options.get('show-apps-button-context-menu-commands');
        separator(menu);
        if (titles.length === commands.length)
            titles.forEach((title, i) => addCommand(menu, bar, title, commands[i]));
        separator(menu);
        for (const {title, cmd} of entries(bar))
            addCommand(menu, bar, title, cmd);
        separator(menu);
        lockItem(menu, bar);
        menu.addAction(_('Everbar Settings'), () => bar.host.openPreferences());
    });
}
