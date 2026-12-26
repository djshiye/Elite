// SPDX-License-Identifier: GPL-2.0-or-later
// The button on the bar and its menu: a search box, the extensions, and a row of tools.
//
// Nothing is looked up or drawn while the menu is closed.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as AnimationUtils from 'resource:///org/gnome/shell/misc/animationUtils.js';
import {ExtensionState, ExtensionType} from 'resource:///org/gnome/shell/misc/extensionUtils.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {Scope} from '../shared/scope.js';
import {RowButton, WEBSITE_URL, listed, managerApp, toggled, webAddress} from './list.js';
import {removeDialog} from './removeDialog.js';
import {Row, iconButton} from './row.js';
import {Tooltip} from './tooltip.js';

const {SETTINGS, REMOVE, HOMEPAGE} = RowButton;

// The tools: the setting that shows each one, its icon and its name.
const TOOLS = [
    ['extension-button', 'application-x-addon-symbolic', () => _('Open the extensions app')],
    ['filter-button', 'view-list-symbolic', () => _('Show hidden extensions')],
    ['remove-button', 'user-trash-symbolic', () => _('Remove extensions')],
    ['homepage-button', 'web-browser-symbolic', () => _('Visit their websites')],
    ['ignore-button', 'view-conceal-symbolic', () => _('Choose what is listed')],
];

const NOTHING = {text: '', kind: ''};

/** What the menu needs to know of one of GNOME's extension objects. */
function entryOf({uuid, state, type, enabled, canChange, hasPrefs, hasUpdate, metadata}) {
    // GNOME would note such a one down as on, but never run it.
    const isOutdated = state === ExtensionState.OUT_OF_DATE;
    return {
        uuid, hasPrefs, hasUpdate, isOutdated,
        canChange: canChange && !isOutdated,
        isOn: enabled && !isOutdated,
        name: metadata.name || uuid,
        url: webAddress(metadata.url),
        isSystem: type === ExtensionType.SYSTEM,
        hasFailed: state === ExtensionState.ERROR,
    };
}

function noteOf(entry, isRemoving) {
    if (entry.hasFailed)
        return {text: _('Error'), kind: 'problem'};
    if (entry.isOutdated)
        return {text: _('Not for this GNOME'), kind: 'problem'};
    if (entry.hasUpdate)
        return {text: _('Update ready'), kind: 'update'};
    if (isRemoving && entry.isSystem)
        return {text: _('System'), kind: ''};
    return NOTHING;
}

export const MenuButton = GObject.registerClass(class EverbarExtensionsButton extends PanelMenu.Button {
    _init(settings) {
        super._init(0.5, _('Extensions'));
        this._settings = settings;
        this._scope = new Scope();
        this._rows = new Map();         // uuid -> Row
        this._withHidden = false;
        this._isChoosing = false;       // what is listed
        this._tap = 0;                  // a modifier key that is down on its own
        this._dialog = null;
        this._refresh = this._scope.beforeRedraw(() => this._update());

        this.add_child(new St.Icon({icon_name: 'application-x-addon-symbolic', style_class: 'system-status-icon'}));
        this._build();

        this.menu.connect('open-state-changed', (_menu, isOpen) => isOpen ? this._opened() : this._closed());
        // Before GNOME's own handling of keys in a menu.
        this._keys = new Clutter.KeyController();
        this._keys.connect('key-press', () => this._onKeyPress());
        this._keys.connect('key-release', () => this._onKeyRelease());
        this.menu.actor.add_action_full('everbar-extensions-keys', Clutter.EventPhase.CAPTURE, this._keys);
        this.menu.actor.connect('captured-event', (_actor, event) => {
            if (event.type() === Clutter.EventType.BUTTON_PRESS)
                this._tap = 0;
            return Clutter.EVENT_PROPAGATE;
        });
        this._scope.connect(Main.extensionManager, 'extension-state-changed', () => this._refreshIfOpen());
        this._scope.connect(settings, 'changed', () => this._refreshIfOpen());
        this.connect('destroy', () => this._end());
    }

    _build() {
        this.menu.actor.add_style_class_name('everbar-extensions');
        const section = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(section);
        const {box} = section;

        this._entry = new St.Entry({
            style_class: 'everbar-extensions-search', hint_text: _('Search extensions'), can_focus: true, x_expand: true,
            accessible_name: _('Search extensions'),
            primary_icon: new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'popup-menu-icon'}),
        });
        this._entry.clutter_text.connect('text-changed', () => {
            this._tooltip.hide();
            this._refreshIfOpen();
            this._isNewSearch = true;
        });
        this._entry.clutter_text.connect('activate', () => this._first && this.rowClicked(this._first));
        box.add_child(this._entry);

        this._message = new St.Label({style_class: 'everbar-extensions-message', x_align: Clutter.ActorAlign.CENTER});
        box.add_child(this._message);

        this._list = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        this._scroll = new St.ScrollView({
            style_class: 'everbar-extensions-list', child: this._list, x_expand: true, clip_to_allocation: true,
            hscrollbar_policy: St.PolicyType.NEVER, vscrollbar_policy: St.PolicyType.AUTOMATIC,
        });
        box.add_child(this._scroll);

        this._tooltip = new Tooltip(this._scope);
        this._tools = new St.BoxLayout({style_class: 'everbar-extensions-tools', x_expand: true});
        const actions = {
            'extension-button': () => this._openManager(),
            'filter-button': () => this._showHidden(!this._withHidden),
            'remove-button': () => this._setRowButton(REMOVE),
            'homepage-button': () => this._setRowButton(HOMEPAGE),
            'ignore-button': () => this._choose(!this._isChoosing),
        };
        this._toolOf = {};
        for (const [key, icon, name] of TOOLS) {
            const tool = iconButton(icon, name());
            tool.x_expand = true;
            tool.x_align = Clutter.ActorAlign.CENTER;
            tool.connect('clicked', actions[key]);
            this._tooltip.watch(tool);
            this._tools.add_child(tool);
            this._toolOf[key] = tool;
        }
        box.add_child(this._tools);
    }

    // ---- opening and closing ----------------------------------------------

    _opened() {
        this._update();
        // GNOME gives the keyboard to the menu itself right after this.
        this._scope.beforeRedraw(() => this.menu.isOpen && this._entry.grab_key_focus())();
    }

    _closed() {
        this._tooltip.hide();
        this._withHidden = this._isChoosing = false;
        this._entry.text = '';
        this._scroll.vadjustment.value = 0;
        this._tap = 0;
    }

    _end() {
        this._dialog?.close();
        this._dialog = null;
        this._scope.dispose();
    }

    /** What an open menu shows, for resume(); null when it is closed. */
    interruptedView() {
        return this.menu.isOpen ? {
            typed: this._entry.text, withHidden: this._withHidden, isChoosing: this._isChoosing,
            scrolled: this._scroll.vadjustment.value,
            focused: [...this._rows.values()].find(row => row.has_key_focus())?.entry.uuid ?? '',
        } : null;
    }

    /** Opens the menu again as it was. */
    resume({typed, withHidden, isChoosing, scrolled, focused}) {
        // The bar has to be in its place first.
        this._scope.timeout(0, () => {
            this.menu.open({animate: false});
            Object.assign(this, {_withHidden: withHidden, _isChoosing: isChoosing});
            this._entry.text = typed;
            this._update();
            this._scope.beforeRedraw(() => {
                this._scroll.vadjustment.value = scrolled;
                this._rows.get(focused)?.grab_key_focus();
            })();
        });
    }

    // ---- what is listed ---------------------------------------------------

    _refreshIfOpen() {
        if (this.menu.isOpen)
            this._refresh();
    }

    _update() {
        const all = Main.extensionManager.getUuids().map(uuid => entryOf(Main.extensionManager.lookup(uuid)));
        const hidden = new Set(this._settings.get_strv('ignore-list'));
        const typed = this._entry.text;
        const shown = listed(all, {hidden, withHidden: this._withHidden || this._isChoosing, typed});
        const rowButton = this._settings.get_uint('button-icon');

        // Before its row may go.
        this._first?.remove_style_class_name('is-first');
        this._first = null;
        const known = new Set(all.map(entry => entry.uuid));
        for (const [uuid, row] of this._rows) {
            if (!known.has(uuid)) {
                this._rows.delete(uuid);
                row.destroy();
            }
        }
        shown.forEach((entry, index) => {
            const row = this._rows.get(entry.uuid) ?? this._addRow(entry.uuid);
            this._list.set_child_at_index(row, index);
            const isHidden = hidden.has(entry.uuid);
            row.showEntry(entry, {
                isHidden, hasSwitch: !this._isChoosing, note: noteOf(entry, rowButton === REMOVE && !this._isChoosing),
                button: this._isChoosing ? {
                    icon: isHidden ? 'view-conceal-symbolic' : 'view-reveal-symbolic',
                    name: isHidden ? _('List %s').format(entry.name) : _('Hide %s').format(entry.name),
                } : this._rowButtonOf(entry, rowButton),
            });
        });
        const uuids = new Set(shown.map(entry => entry.uuid));
        for (const [uuid, row] of this._rows)
            row.visible = uuids.has(uuid);

        // Enter switches the first one that fits, so it stands out.
        this._first = typed.trim() && shown.length ? this._rows.get(shown[0].uuid) : null;
        this._first?.add_style_class_name('is-first');
        if (this._isNewSearch)
            this._scroll.vadjustment.value = 0;
        this._isNewSearch = false;

        this._message.text = this._isChoosing && shown.length ? _('Click the ones you don’t want in the list')
            : shown.length ? '' : typed ? _('No extension has that name') : _('Nothing to list');
        this._message.visible = this._message.text !== '';
        this._scroll.visible = shown.length > 0;
        this._updateTools(rowButton, all.some(entry => hidden.has(entry.uuid)));

        // What had the keyboard may be gone.
        const focus = global.stage.key_focus;
        if (!focus?.mapped || !this.menu.actor.contains(focus))
            this._entry.grab_key_focus();
    }

    _addRow(uuid) {
        const row = new Row(this);
        for (const actor of [row, row.button]) {
            actor.connect('key-focus-in', () => {
                if (!row.hover)
                    AnimationUtils.ensureActorVisibleInScrollView(this._scroll, row);
            });
        }
        this._rows.set(uuid, row);
        this._list.add_child(row);
        return row;
    }

    _rowButtonOf({name, hasPrefs, isSystem, url}, which) {
        if (which === REMOVE)
            return isSystem ? null : {icon: 'user-trash-symbolic', name: _('Remove %s').format(name)};
        if (which === HOMEPAGE)
            return url ? {icon: 'web-browser-symbolic', name: _('Website of %s').format(name)} : null;
        return hasPrefs ? {icon: 'applications-system-symbolic', name: _('Settings of %s').format(name)} : null;
    }

    _updateTools(rowButton, hasHidden) {
        this._tooltip.isOn = this._settings.get_boolean('enable-tooltip');
        for (const [key, tool] of Object.entries(this._toolOf))
            tool.visible = this._settings.get_boolean(key);
        const {'filter-button': filter, 'ignore-button': choose, 'remove-button': remove, 'homepage-button': home} = this._toolOf;
        filter.visible &&= hasHidden && !this._isChoosing;
        filter.checked = this._withHidden;
        choose.checked = this._isChoosing;
        remove.checked = rowButton === REMOVE;
        home.checked = rowButton === HOMEPAGE;
        this._tools.visible = this._tools.get_children().some(tool => tool.visible);
    }

    // ---- what the clicks do -----------------------------------------------

    rowClicked({entry}) {
        const {uuid, isOn, canChange} = entry;
        if (this._isChoosing)
            this._settings.set_strv('ignore-list', toggled(this._settings.get_strv('ignore-list'), uuid));
        else if (canChange && isOn)
            Main.extensionManager.disableExtension(uuid);
        else if (canChange)
            Main.extensionManager.enableExtension(uuid);
    }

    rowButtonClicked(row) {
        const {uuid, url} = row.entry;
        if (this._isChoosing) {
            this.rowClicked(row);
            return;
        }
        if (!row.button.reactive)
            return;
        this.menu.close();
        const which = this._settings.get_uint('button-icon');
        if (which === REMOVE)
            this._askToRemove(row.entry);
        else if (which === HOMEPAGE)
            this._visit(url);
        else
            Main.extensionManager.openExtensionPrefs(uuid, '', {});
    }

    _askToRemove(entry) {
        this._dialog?.close();
        this._dialog = removeDialog(entry, () => (this._dialog = null));
        this._dialog.open();
    }

    _setRowButton(which) {
        const now = this._settings.get_uint('button-icon');
        this._choose(false);
        this._settings.set_uint('button-icon', now === which ? SETTINGS : which);
    }

    _showHidden(withHidden) {
        this._withHidden = withHidden;
        this._isChoosing = false;
        this._refresh();
    }

    _choose(isChoosing) {
        this._isChoosing = isChoosing;
        this._refresh();
    }

    _openManager() {
        this.menu.close();
        const apps = Shell.AppSystem.get_default();
        const id = managerApp(this._settings.get_string('extension-appid'), app => apps.lookup_app(app) !== null);
        if (id)
            apps.lookup_app(id).activate();
        else
            this._visit(WEBSITE_URL);
    }

    _visit(url) {
        try {
            Gio.AppInfo.launch_default_for_uri(url, global.create_app_launch_context(0, -1));
        } catch (e) {
            Main.notifyError(_('The website could not be opened'), e.message);
        }
    }

    // ---- the keyboard -----------------------------------------------------

    _onKeyRelease() {
        const [, key] = this._keys.get_key();
        const tap = this._tap;
        this._tap = 0;
        if (key === tap)
            this._onTap(key);
        return Clutter.EVENT_PROPAGATE;
    }

    /** Right Shift, right Ctrl and left Ctrl do something when they are pressed and let go of on their own. */
    _onTap(key) {
        if (key === Clutter.KEY_Shift_R) {
            this._showHidden(!this._withHidden);
        } else if (key === Clutter.KEY_Control_R) {
            this._choose(!this._isChoosing);
        } else {
            const focus = global.stage.key_focus;
            const row = [...this._rows.values()].find(r => r.contains(focus)) ?? this._first;
            if (row)
                this.rowButtonClicked(row);
        }
    }

    /** Tab and the arrow go from a row to the button in it, and back. */
    _goSideways(key) {
        const focus = global.stage.key_focus;
        const row = [...this._rows.values()].find(r => r.contains(focus));
        if (!row)
            return false;
        const isMirrored = row.get_text_direction() === Clutter.TextDirection.RTL;
        const [forth, back] = isMirrored ? [Clutter.KEY_Left, Clutter.KEY_Right] : [Clutter.KEY_Right, Clutter.KEY_Left];
        if (focus === row && row.button.can_focus && [forth, Clutter.KEY_Tab].includes(key))
            row.button.grab_key_focus();
        else if (focus === row.button && row.can_focus && [back, Clutter.KEY_ISO_Left_Tab].includes(key))
            row.grab_key_focus();
        else
            // There is nothing further on, and GNOME would open the menu next to this one.
            return [forth, back].includes(key);
        return true;
    }

    _onKeyPress() {
        const [, key] = this._keys.get_key();
        this._tap = [Clutter.KEY_Shift_R, Clutter.KEY_Control_R, Clutter.KEY_Control_L].includes(key) ? key : 0;
        const [, held] = this._keys.get_state();
        if (held & Clutter.ModifierType.MOD1_MASK && key >= Clutter.KEY_1 && key <= Clutter.KEY_9) {
            this._tools.get_children().filter(tool => tool.visible)[key - Clutter.KEY_1]?.emit('clicked', 1);
            return Clutter.EVENT_STOP;
        }
        if (held & (Clutter.ModifierType.MOD1_MASK | Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.SUPER_MASK))
            return Clutter.EVENT_PROPAGATE;

        const text = this._entry.clutter_text;
        const isTyping = text.has_key_focus();
        if (key === Clutter.KEY_Escape && this._entry.text) {
            this._entry.text = '';
            this._entry.grab_key_focus();
            return Clutter.EVENT_STOP;
        }
        if (isTyping) {
            if (key !== Clutter.KEY_Down)
                return Clutter.EVENT_PROPAGATE;
            this._list.get_children().filter(row => row.visible).flatMap(row => [row, row.button])
                .find(actor => actor.can_focus)?.grab_key_focus();
            return Clutter.EVENT_STOP;
        }
        if (this._goSideways(key))
            return Clutter.EVENT_STOP;
        // Typing goes on in the search box from anywhere in the menu.
        const letter = String.fromCodePoint(Clutter.keysym_to_unicode(key));
        if (key === Clutter.KEY_Delete)
            this._entry.text = '';
        else if (key === Clutter.KEY_BackSpace)
            this._entry.text = [...this._entry.text].slice(0, -1).join('');
        else if (/[^\s\p{C}]/u.test(letter))
            this._entry.text += letter;
        else
            return Clutter.EVENT_PROPAGATE;
        this._entry.grab_key_focus();
        text.set_cursor_position(-1);
        text.set_selection_bound(-1);
        return Clutter.EVENT_STOP;
    }
});
