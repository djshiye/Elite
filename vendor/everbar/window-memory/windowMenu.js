// SPDX-License-Identifier: GPL-2.0-or-later
// Window memory in the menu of a window's title bar: an item that opens what applies to this window, as switches.
// They are in a menu of their own, because below the items of GNOME's they wouldn't fit on a screen.
import St from 'gi://St';
import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {isOwnRule, makeName, readName} from './rules.js';

const TITLES = {
    'restore-size': 'Bring back its size',
    'restore-position': 'Bring back its place',
    'restore-maximized': 'Maximised, if it was',
    'restore-workspace': 'On its workspace',
    'switch-to-workspace': 'Go to that workspace',
    'restore-minimized': 'Minimised, if it was',
    'restore-above': 'Always on top, if it was',
    'restore-sticky': 'On every workspace, if it was',
    'locked': 'Keep the saved place as it is',
};
// A setting that does nothing without another one.
const NEEDS = {'switch-to-workspace': 'restore-workspace'};

function switchItem(text, onChange) {
    const item = new PopupMenu.PopupSwitchMenuItem(text, false);
    // The menu stays, so that several can be changed in one go.
    item.activate = () => item.toggle();
    item.connect('toggled', (_i, on) => onChange(on));
    return item;
}

export class WindowMenuPart {
    constructor(memory, settings) {
        this._memory = memory;
        this._settings = settings;
        this._manager = Main.wm._windowMenuManager;
        if (!this._manager)
            return;
        this._source = new St.Widget({reactive: true, visible: false, width: 1, height: 1});
        Main.uiGroup.add_child(this._source);
        this._menus = new PopupMenu.PopupMenuManager(this._source);
        // On the object itself, as others change what it has from its class.
        const part = this;
        this._own = function (window, ...rest) {
            Object.getPrototypeOf(this).showWindowMenuForWindow.call(this, window, ...rest);
            const menu = this._manager.activeMenu;
            if (!menu?.isOpen || !part._memory.look(window))
                return;
            const {x, y} = this._sourceActor;
            menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            menu.addAction('Window memory…', () => part._open(window, x, y));
        };
        this._manager.showWindowMenuForWindow = this._own;
    }

    destroy() {
        if (this._manager?.showWindowMenuForWindow === this._own)
            delete this._manager.showWindowMenuForWindow;
        this._menu?.destroy();
        this._source?.destroy();
    }

    _open(window, x, y) {
        const memory = this._memory;
        if (!memory.look(window))
            return;
        this._menu?.destroy();
        const menu = new PopupMenu.PopupMenu(this._source, 0, St.Side.TOP);
        this._menu = menu;
        menu.actor.add_style_class_name('window-menu');
        menu.actor.hide();
        Main.uiGroup.add_child(menu.actor);
        this._menus.addMenu(menu);
        menu.connect('open-state-changed', (_m, isOpen) => isOpen || menu.destroy());
        menu.connect('destroy', () => {
            if (this._menu !== menu)
                return;
            this._menu = null;
            this._source.hide();
        });
        window.connectObject('unmanaging', () => menu.close(), menu.actor);
        const status = new PopupMenu.PopupMenuItem('', {reactive: false, can_focus: false});
        const nameNow = () => (({rule, app}) => rule ?? app)(memory.look(window));
        const setOption = (key, on) => memory.changeRules(rules => {
            const {usual} = memory.look(window);
            const name = nameNow();
            const {[key]: _old, ...rule} = rules.get(name) ?? {};
            if (on !== usual[key])
                rule[key] = on;
            this._setRule(rules, name, rule);
        });

        const takesPart = switchItem('Remember this app’s windows', on => {
            memory.changeRules(rules => {
                const {enabled: _old, ...rule} = rules.get(nameNow()) ?? {};
                if (!on || this._settings.get_boolean('only-rules'))
                    rule.enabled = on;
                this._setRule(rules, nameNow(), rule);
            });
        });
        const byTitle = switchItem('Only windows with this title', on => {
            const {app, rule} = memory.look(window);
            const title = makeName({by: 'title', isPattern: false, text: window.get_title() ?? ''});
            memory.changeRules(rules => on ? rules.set(title, {...rules.get(rule ?? app)}) : rules.delete(rule));
            if (!on)
                memory.forget(rule);
        });
        const options = Object.entries(TITLES).map(([key, text]) => [key, switchItem(text, on => {
            // Without a saved place there would be nothing to keep.
            if (key === 'locked' && on && !memory.hasPlace(window))
                memory.saveNow(window);
            setOption(key, on);
        })]);
        const save = new PopupMenu.PopupMenuItem('Save where it is now');
        save.connect('activate', () => memory.saveNow(window));
        const more = new PopupMenu.PopupMenuItem('More settings…');
        more.connect('activate', () => {
            this._settings.set_string('request', `show:${nameNow()}`);
            memory.host.openPreferences();
        });

        const update = () => {
            const now = memory.look(window);
            if (!now)
                return;
            const {by, isPattern} = readName(now.rule ?? now.app);
            status.label.text = now.isPaused ? 'Paused' : isPattern ? 'Goes by your search pattern'
                : by === 'title' ? 'Goes by this window’s title' : now.takesPart ? 'Goes by the app' : 'Left alone';
            takesPart.label.text = by === 'title' ? 'Remember these windows' : 'Remember this app’s windows';
            takesPart.setToggleState(now.takesPart);
            takesPart.setSensitive(!now.isPaused);
            byTitle.setToggleState(by === 'title');
            // A pattern can be about many windows, so it isn't changed from one of them.
            byTitle.setSensitive(!(by === 'title' && isPattern) && !!window.get_title()?.trim());
            for (const [key, item] of options) {
                item.setToggleState(now.options[key]);
                item.setSensitive(now.takesPart && (!NEEDS[key] || now.options[NEEDS[key]]));
            }
            save.setSensitive(now.takesPart);
        };
        const line = () => new PopupMenu.PopupSeparatorMenuItem();
        const items = [status, takesPart, byTitle, line(), ...options.map(([, item]) => item), line(), save, more];
        items.forEach(item => menu.addMenuItem(item));
        update();
        this._settings.connectObject('changed', update, menu.actor);

        // As high up as it takes to have all of it on the screen.
        const {index = Main.layoutManager.primaryIndex} = Main.layoutManager.findMonitorForPoint(x, y) ?? {};
        const area = Main.layoutManager.getWorkAreaForMonitor(index);
        menu.actor.show();
        const [, height] = menu.actor.get_preferred_height(-1);
        this._source.show();
        this._source.set_position(x, Math.max(area.y, Math.min(y, area.y + area.height - height - this._source.height)));
        menu.open(BoxPointer.PopupAnimation.FADE);
        menu.actor.navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
    }

    _setRule(rules, name, rule) {
        if (isOwnRule(name) || Object.keys(rule).length)
            rules.set(name, rule);
        else
            rules.delete(name);
    }
}
