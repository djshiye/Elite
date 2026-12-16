// SPDX-License-Identifier: Apache-2.0
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {gettext as _, ngettext} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';

import {EngineState, MAX_VOLUME} from './backend.js';
import {addMiddleClickHandler, addScrollHandler, verticalBox} from './input.js';
import {AppLookup} from './appLookup.js';
import {VolumeRow, volumeIconName} from './volumeRow.js';

const MIXER_APP_ID = 'io.github.djshiye.SoundMix.desktop';
const SOUND_SETTINGS_APP_ID = 'gnome-sound-panel.desktop';
const SCROLL_STEP = 0.05;

function subtitleFor(app) {
    if (app.titles.length === 1)
        return app.titles[0];
    const count = app.streamIds.length;
    if (count < 2)
        return '';
    // Translators: shown next to an app that plays several things at once.
    return ngettext('%d stream', '%d streams', count).replace('%d', count);
}

export class SoundMixIndicator extends PanelMenu.Button {
    static {
        GObject.registerClass(this);
    }

    _init(extension, mixer, settings) {
        super._init(0.5, _('SoundMix'));

        this._extension = extension;
        this._mixer = mixer;
        this._settings = settings;
        this._rows = new Map(); // app key → VolumeRow
        this._lookup = new AppLookup();

        this._gicon = Gio.icon_new_for_string(
            `${extension.path}/icons/soundmix-symbolic.svg`);
        this.add_child(new St.Icon({
            gicon: this._gicon,
            style_class: 'system-status-icon',
        }));

        this._buildMenu();

        this._mixerIds = [
            // While the popup is closed nobody sees the rows: opening it
            // rebuilds them (_onOpenChanged), so changes can wait till then.
            mixer.connect('apps-changed', () => {
                if (this.menu.isOpen)
                    this._syncApps();
            }),
            mixer.connect('levels',
                (_m, peaks, outputPeak) => this._onLevels(peaks, outputPeak)),
            mixer.connect('output-changed', () => this._syncOutput()),
            mixer.connect('engine-state-changed', () => this._syncEngineState()),
        ];
        this._settingsId = settings.connect('changed', () => this._syncAll());
        this.menu.connect('open-state-changed', (_menu, open) => this._onOpenChanged(open));
        addScrollHandler(this, steps => this._onScroll(steps));
        addMiddleClickHandler(this, () => this._toggleOutputMute());

        this._syncAll();
    }

    destroy() {
        this._mixer.watchLevels(false);
        this._mixerIds.forEach(id => this._mixer.disconnect(id));
        this._mixerIds = [];
        this._settings.disconnect(this._settingsId);
        this._lookup.destroy();
        this._rows.clear();
        super.destroy();
    }

    get _maxVolume() {
        return this._settings.get_boolean('allow-overamplify') ? MAX_VOLUME : 1;
    }

    // -- construction -------------------------------------------------------

    _buildMenu() {
        this.menu.box.add_style_class_name('soundmix-menu');

        this._outputRow = new VolumeRow();
        this._outputRow.add_style_class_name('soundmix-output');
        this._outputRow.setIconName('audio-speakers-symbolic');
        this._outputRow.connect('volume-changed',
            (_row, volume) => this._mixer.setOutputVolume(volume));
        this._outputRow.connect('mute-toggled', () => {
            const output = this._mixer.output;
            if (output)
                this._mixer.setOutputMute(!output.muted);
        });
        this.menu.addMenuItem(this._outputRow);

        this._outputSeparator = new PopupMenu.PopupSeparatorMenuItem();
        this.menu.addMenuItem(this._outputSeparator);

        // App rows live in a scroll view so a long list never leaves the screen.
        this._streamSection = new PopupMenu.PopupMenuSection();
        this._scrollView = new St.ScrollView({
            style_class: 'soundmix-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
            child: this._streamSection.actor,
        });
        this._listAdjustment.connect('changed', () => this._syncScrollBehaviour());
        const scrollSection = new PopupMenu.PopupMenuSection();
        scrollSection.actor.add_child(this._scrollView);
        this.menu.addMenuItem(scrollSection);

        this._emptyItem = this._buildEmptyState();
        this.menu.addMenuItem(this._emptyItem);

        this._statusItem = this._buildStatus();
        this.menu.addMenuItem(this._statusItem);

        this._hintItem = this._buildKeyboardHint();
        this.menu.addMenuItem(this._hintItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this.menu.addMenuItem(this._buildFooter());
    }

    _buildEmptyState() {
        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'soundmix-empty',
        });
        const box = verticalBox({
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        box.add_child(new St.Icon({
            gicon: this._gicon,
            icon_size: 48,
            style_class: 'soundmix-empty-icon',
            opacity: 100,
            x_align: Clutter.ActorAlign.CENTER,
        }));
        box.add_child(new St.Label({
            text: _('Nothing is playing'),
            style_class: 'soundmix-empty-title',
            x_align: Clutter.ActorAlign.CENTER,
        }));
        box.add_child(new St.Label({
            text: _('Apps show up here as soon as they make sound.'),
            opacity: 165,
            style_class: 'soundmix-empty-text',
            x_align: Clutter.ActorAlign.CENTER,
        }));
        item.add_child(box);
        return item;
    }

    _buildStatus() {
        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'soundmix-status',
        });
        item.add_child(new St.Icon({
            icon_name: 'dialog-information-symbolic',
            icon_size: 16,
            opacity: 165,
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._statusLabel = new St.Label({
            opacity: 165,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._statusLabel.clutter_text.set({
            line_wrap: true,
            ellipsize: Pango.EllipsizeMode.NONE,
        });
        item.add_child(this._statusLabel);

        this._restartButton = new St.Button({
            label: _('Restart'),
            style_class: 'button soundmix-footer-button',
            can_focus: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._restartButton.connect('clicked', () => this._mixer.restartEngine());
        item.add_child(this._restartButton);
        return item;
    }

    // Shown once the keyboard is used in the popup, so the keys are discoverable
    // without getting in the way of mouse users.
    _buildKeyboardHint() {
        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'soundmix-hint',
        });
        item.visible = false;
        item.add_child(new St.Label({
            // Translators: keyboard help under the app list. Keep it short.
            text: _('←  →  volume      M  mute      ↑  ↓  next app'),
            opacity: 165,
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        }));
        return item;
    }

    _buildFooter() {
        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
            style_class: 'soundmix-footer',
        });

        const launcher = (label, appId) => {
            const button = new St.Button({
                label,
                style_class: 'button soundmix-footer-button',
                can_focus: true,
            });
            button.connect('clicked', () => {
                Shell.AppSystem.get_default().lookup_app(appId)?.activate();
                this.menu.close();
            });
            return button;
        };

        this._mixerButton = launcher(_('Open Mixer'), MIXER_APP_ID);
        this._soundSettingsButton = launcher(_('Sound Settings'), SOUND_SETTINGS_APP_ID);

        const prefsButton = this._prefsButton = new St.Button({
            style_class: 'icon-button flat soundmix-prefs',
            can_focus: true,
            accessible_name: _('SoundMix Settings'),
            child: new St.Icon({icon_name: 'emblem-system-symbolic', icon_size: 16}),
        });
        prefsButton.connect('clicked', () => {
            this._extension.openPreferences();
            this.menu.close();
        });

        item.add_child(this._mixerButton);
        item.add_child(this._soundSettingsButton);
        item.add_child(new St.Widget({x_expand: true}));
        item.add_child(prefsButton);
        return item;
    }

    // -- state → UI ---------------------------------------------------------

    _syncAll() {
        this._outputRow.setMaximum(this._maxVolume);
        this._syncOutput();
        this._syncApps(true);
        this._syncEngineState();
        this._syncLevelWatch();
    }

    _syncOutput() {
        const output = this._mixer.output;
        const show = this._settings.get_boolean('show-output') && output !== null;
        this._outputRow.visible = show;
        this._outputSeparator.visible = show;
        if (!output)
            return;
        this._outputRow.setLabels(_('Output'), output.description);
        this._outputRow.setVolume(output.volume);
        this._outputRow.setMuted(output.muted);
    }

    _visibleApps() {
        const showInactive = this._settings.get_boolean('show-inactive');
        return this._mixer.apps.filter(app => showInactive || app.active);
    }

    /**
     * Brings the rows in line with the apps. While the popup is open, rows
     * that stay are updated in place and keep their position, so nothing
     * jumps around under the pointer; `reorder` sorts them again.
     */
    _syncApps(reorder = !this.menu.isOpen) {
        const apps = this._visibleApps();
        const wanted = new Set(apps.map(app => app.key));
        let sameSet = wanted.size === this._rows.size;
        for (const [key, row] of this._rows) {
            if (!wanted.has(key)) {
                row.destroy();
                this._rows.delete(key);
                sameSet = false;
            }
        }

        if (reorder || !sameSet) {
            const names = new Map(apps.map(app => [app.key, this._lookup.find(app).name]));
            apps.sort((a, b) => Number(b.active) - Number(a.active) ||
                names.get(a.key).localeCompare(names.get(b.key)) ||
                a.key.localeCompare(b.key));
        }

        apps.forEach((app, position) => {
            let row = this._rows.get(app.key);
            if (!row) {
                row = this._createRow(app.key);
                this._rows.set(app.key, row);
                this._streamSection.addMenuItem(row, position);
            } else if (reorder || !sameSet) {
                this._streamSection.moveMenuItem(row, position);
            }
            this._updateRow(row, app);
        });

        const empty = apps.length === 0;
        this._emptyItem.visible = empty;
        this._scrollView.visible = !empty;
    }

    _createRow(key) {
        const row = new VolumeRow();
        row.connect('volume-changed',
            (_row, volume) => this._mixer.setAppVolume(key, volume));
        row.connect('mute-toggled', () => {
            const app = this._mixer.app(key);
            if (app)
                this._mixer.setAppMute(key, !app.muted);
        });
        row.connect('key-focus-in', () => {
            ensureActorVisibleInScrollView(this._scrollView, row);
            // Focus that did not come from the pointer came from the keyboard.
            if (!row.hover)
                this._hintItem.visible = true;
        });
        row.setScrollAdjusts(!this._listOverflows());
        return row;
    }

    _updateRow(row, app) {
        const {gicon, name} = this._lookup.find(app);
        row.setIcon(gicon);
        row.setLabels(name || _('Unknown app'), subtitleFor(app));
        row.setMaximum(this._maxVolume);
        row.setVolume(app.volume);
        row.setMuted(app.muted);
        row.setActive(app.active);
    }

    get _listAdjustment() {
        return this._scrollView.vadjustment ?? this._scrollView.vscroll.adjustment;
    }

    _listOverflows() {
        const adjustment = this._listAdjustment;
        return adjustment.upper > adjustment.page_size + 1;
    }

    // In a list long enough to scroll, the wheel scrolls the list; otherwise
    // it adjusts the app under the pointer.
    _syncScrollBehaviour() {
        const adjusts = !this._listOverflows();
        for (const row of this._rows.values())
            row.setScrollAdjusts(adjusts);
    }

    _syncEngineState() {
        const state = this._mixer.engineState;
        const wantMeters = this._settings.get_boolean('show-meters');
        let text = null;
        if (state === EngineState.CRASHED)
            text = _('The SoundMix engine stopped. Volume control still works, without level meters.');
        else if (state === EngineState.OUTDATED)
            text = _('The SoundMix engine is a different version. Update SoundMix to get level meters back.');
        else if (state === EngineState.MISSING && wantMeters)
            text = _('Install the SoundMix engine to see live level meters.');

        this._statusItem.visible = text !== null;
        this._statusLabel.text = text ?? '';
        this._restartButton.visible = state === EngineState.CRASHED;

        if (state !== EngineState.CONNECTED)
            this._hideMeters();
    }

    _hideMeters() {
        this._outputRow.hideMeter();
        for (const row of this._rows.values())
            row.hideMeter();
    }

    _syncLevelWatch() {
        const watch = this.menu.isOpen && this._settings.get_boolean('show-meters');
        this._mixer.watchLevels(watch);
        if (!watch)
            this._hideMeters();
    }

    _onLevels(peaks, outputPeak) {
        if (!this.menu.isOpen || !this._settings.get_boolean('show-meters'))
            return;
        if (outputPeak !== null)
            this._outputRow.setPeak(outputPeak);
        for (const [key, peak] of peaks)
            this._rows.get(key)?.setPeak(peak);
    }

    _onOpenChanged(open) {
        if (open) {
            const appSystem = Shell.AppSystem.get_default();
            this._mixerButton.visible = appSystem.lookup_app(MIXER_APP_ID) !== null;
            this._soundSettingsButton.visible =
                appSystem.lookup_app(SOUND_SETTINGS_APP_ID) !== null;
            this._syncApps(true);
            this._listAdjustment.value = 0;
        } else {
            this._hintItem.visible = false;
        }
        this._syncLevelWatch();
    }

    // -- top-bar icon gestures ----------------------------------------------

    // Scrolling on the top-bar icon changes the output volume.
    _onScroll(steps) {
        const output = this._mixer.output;
        if (!output || steps === 0)
            return;

        const volume = Math.min(Math.max(output.volume + steps * SCROLL_STEP, 0),
            this._maxVolume);
        this._mixer.setOutputVolume(volume);
        this._showOsd(volume, output.muted);
    }

    // Middle-click on the top-bar icon mutes the output.
    _toggleOutputMute() {
        const output = this._mixer.output;
        if (!output)
            return;
        this._mixer.setOutputMute(!output.muted);
        this._showOsd(output.volume, !output.muted);
    }

    _showOsd(volume, muted) {
        const icon = new Gio.ThemedIcon({name: volumeIconName(volume, muted)});
        const level = muted ? 0 : volume;
        Main.osdWindowManager.showAll(icon, null, level, this._maxVolume);
    }
}
