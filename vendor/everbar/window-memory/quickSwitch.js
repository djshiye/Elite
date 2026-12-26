// SPDX-License-Identifier: GPL-2.0-or-later
// Window memory in GNOME's Quick Settings: a switch that pauses it, and a menu to put all windows back.
import Gio from 'gi://Gio';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const ICON = 'view-restore-symbolic';

export class QuickSwitch {
    constructor(memory, settings) {
        const toggle = new QuickMenuToggle({title: 'Windows', iconName: ICON, toggleMode: true});
        settings.bind('paused', toggle, 'checked', Gio.SettingsBindFlags.INVERT_BOOLEAN);
        const update = () => (toggle.subtitle = settings.get_boolean('paused') ? 'Paused' : 'Remembered');
        settings.connectObject('changed::paused', update, toggle);
        update();
        toggle.menu.setHeader(ICON, 'Window memory', 'Windows open where you left them');
        toggle.menu.addAction('Put all windows back', () => memory.restoreAll());
        toggle.menu.addAction('Settings', () => {
            Main.panel.closeQuickSettings();
            memory.host.openPreferences();
        });
        this._indicator = new SystemIndicator();
        this._indicator.quickSettingsItems.push(toggle);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    destroy() {
        this._indicator.quickSettingsItems.forEach(item => item.destroy());
        this._indicator.destroy();
    }
}
