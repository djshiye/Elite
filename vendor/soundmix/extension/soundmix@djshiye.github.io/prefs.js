// SPDX-License-Identifier: Apache-2.0
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences, gettext as _} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const SHORTCUT_KEY = 'toggle-popup';

// Keys that are only ever part of a shortcut, never the shortcut itself.
const MODIFIER_KEYS = new Set([
    Gdk.KEY_Shift_L, Gdk.KEY_Shift_R, Gdk.KEY_Control_L, Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R,
    Gdk.KEY_Super_L, Gdk.KEY_Super_R, Gdk.KEY_Hyper_L, Gdk.KEY_Hyper_R,
    Gdk.KEY_ISO_Level3_Shift, Gdk.KEY_Caps_Lock, Gdk.KEY_Num_Lock,
]);

export default class SoundMixPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        const page = new Adw.PreferencesPage();
        window.add(page);

        const popup = new Adw.PreferencesGroup({title: _('Popup')});
        page.add(popup);

        const addSwitch = (key, title, subtitle) => {
            const row = new Adw.SwitchRow({title, subtitle});
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            popup.add(row);
        };
        addSwitch('show-output', _('Output volume'),
            _('Show the speaker or headphone volume above the apps'));
        addSwitch('show-inactive', _('Paused apps'),
            _('Keep apps in the list while they are paused'));
        addSwitch('show-meters', _('Level meters'),
            _('Show live sound levels. Needs the SoundMix engine'));
        addSwitch('allow-overamplify', _('Over-amplification'),
            _('Let volumes go up to 150%. May distort the sound'));

        const keyboard = new Adw.PreferencesGroup({
            title: _('Keyboard'),
            description: _('In the popup: ↑ ↓ pick an app, ← → change its volume, M mutes it.'),
        });
        page.add(keyboard);
        keyboard.add(this._buildShortcutRow(window, settings));
    }

    _buildShortcutRow(window, settings) {
        const row = new Adw.ActionRow({
            title: _('Open the popup'),
            subtitle: _('Select to choose another shortcut'),
            activatable: true,
        });

        const label = new Gtk.ShortcutLabel({
            disabled_text: _('Off'),
            valign: Gtk.Align.CENTER,
        });
        row.add_suffix(label);

        const reset = new Gtk.Button({
            icon_name: 'edit-undo-symbolic',
            tooltip_text: _('Back to the default shortcut'),
            valign: Gtk.Align.CENTER,
            css_classes: ['flat'],
        });
        reset.connect('clicked', () => settings.reset(SHORTCUT_KEY));
        row.add_suffix(reset);

        const sync = () => {
            label.accelerator = settings.get_strv(SHORTCUT_KEY)[0] ?? '';
            reset.sensitive = settings.get_user_value(SHORTCUT_KEY) !== null;
        };
        const changedId = settings.connect(`changed::${SHORTCUT_KEY}`, sync);
        window.connect('close-request', () => {
            settings.disconnect(changedId);
            return false;
        });
        sync();

        row.connect('activated', () => this._askForShortcut(window, settings));
        return row;
    }

    _askForShortcut(parent, settings) {
        const status = new Adw.StatusPage({
            icon_name: 'preferences-desktop-keyboard-shortcuts-symbolic',
            title: _('Press the new shortcut'),
            description: _('Esc cancels. Backspace turns the shortcut off.'),
        });
        const dialog = new Adw.Window({
            transient_for: parent,
            modal: true,
            resizable: false,
            default_width: 420,
            default_height: 300,
            title: _('Open the popup'),
            content: status,
        });

        const keys = new Gtk.EventControllerKey();
        keys.connect('key-pressed', (_controller, keyval, keycode, state) => {
            const modifiers = state & Gtk.accelerator_get_default_mod_mask();

            if (MODIFIER_KEYS.has(keyval))
                return Gdk.EVENT_STOP;
            if (modifiers === 0 && keyval === Gdk.KEY_Escape) {
                dialog.close();
                return Gdk.EVENT_STOP;
            }
            if (modifiers === 0 && keyval === Gdk.KEY_BackSpace) {
                settings.set_strv(SHORTCUT_KEY, []);
                dialog.close();
                return Gdk.EVENT_STOP;
            }
            // A plain or shifted key would take that key away from typing.
            if ((modifiers & ~Gdk.ModifierType.SHIFT_MASK) === 0 ||
                !Gtk.accelerator_valid(keyval, modifiers)) {
                status.description = _('Add Ctrl, Alt or Super to the key, for example Super+Shift+A.');
                return Gdk.EVENT_STOP;
            }

            settings.set_strv(SHORTCUT_KEY, [Gtk.accelerator_name_with_keycode(
                null, keyval, keycode, modifiers)]);
            dialog.close();
            return Gdk.EVENT_STOP;
        });
        dialog.add_controller(keys);

        // Shortcuts the desktop already uses never reach this dialog, so they
        // cannot be taken away from it by accident.
        dialog.present();
    }
}
