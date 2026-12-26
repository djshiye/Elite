// SPDX-License-Identifier: GPL-2.0-or-later
// One extension in the menu: its name, a word if something is up with it, a button, and its switch.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

/** A round button with an icon; its name is for screen readers and the tooltip. */
export function iconButton(iconName, name) {
    return new St.Button({
        style_class: 'everbar-extension-button', can_focus: true, track_hover: true, accessible_name: name,
        y_align: Clutter.ActorAlign.CENTER, child: new St.Icon({icon_name: iconName, style_class: 'popup-menu-icon'}),
    });
}

/** `menu` hears of clicks: rowClicked(row) and rowButtonClicked(row). */
export const Row = GObject.registerClass(class EverbarExtensionRow extends PopupMenu.PopupSwitchMenuItem {
    _init(menu) {
        super._init('', false, {style_class: 'everbar-extension'});
        this._menu = menu;
        this.label.set({x_expand: true, x_align: Clutter.ActorAlign.FILL});
        this.label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._note = new St.Label({style_class: 'everbar-extension-note', y_align: Clutter.ActorAlign.CENTER});
        // A long name makes room for it, not the other way round.
        this._note.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        this.insert_child_above(this._note, this.label);
        this.button = iconButton('applications-system-symbolic', '');
        this.button.connect('clicked', () => this._menu.rowButtonClicked(this));
        this.insert_child_above(this.button, this._note);
        this._statusBin.x_expand = false;
        // The switch can also be dragged.
        this.connect('toggled', () => {
            if (!this._isShowing)
                this._menu.rowClicked(this);
        });
    }

    /** entry: see menu.js. button: {icon, name} or null. note: {text, kind}. */
    showEntry(entry, {button, note, isHidden, hasSwitch}) {
        this.entry = entry;
        this._isShowing = true;
        this.label.text = entry.name;
        this.state = entry.isOn;
        this._isShowing = false;
        this.setSensitive(entry.canChange || !hasSwitch);
        this._statusBin.visible = hasSwitch;
        this._note.text = note.text;
        this._note.visible = note.text !== '';
        for (const kind of ['update', 'problem'])
            this._note[kind === note.kind ? 'add_style_pseudo_class' : 'remove_style_pseudo_class'](kind);
        this.label.opacity = isHidden ? 140 : 255;
        // Without a button its place stays, so the switches and the names keep theirs.
        this.button.opacity = button ? 255 : 0;
        this.button.reactive = this.button.can_focus = button !== null;
        if (button) {
            this.button.child.icon_name = button.icon;
            this.button.accessible_name = button.name;
        }
    }

    // GNOME's own would close the menu.
    activate(event) {
        if (event?.type() === Clutter.EventType.BUTTON_RELEASE && event.get_button() === Clutter.BUTTON_SECONDARY)
            this._menu.rowButtonClicked(this);
        else
            this._menu.rowClicked(this);
    }
});
