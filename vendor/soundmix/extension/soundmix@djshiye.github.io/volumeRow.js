// SPDX-License-Identifier: Apache-2.0
//
// One row of the popup: icon, name, subtitle, percentage, slider, level meter
// and a mute button. Used for every app and for the output device.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {addKeyHandler, addScrollHandler, createSlider, verticalBox} from './input.js';

const METER_RELEASE_MS = 180;
const KEY_STEP = 0.05;
const SCROLL_STEP = 0.02;

// St's CSS has no `opacity`, so dimming is done on the actors.
const OPACITY_FULL = 255;
const OPACITY_SECONDARY = 165;
const OPACITY_DIMMED = 100;

export function volumeIconName(volume, muted) {
    if (muted || volume <= 0)
        return 'audio-volume-muted-symbolic';
    if (volume > 1)
        return 'audio-volume-overamplified-symbolic';
    if (volume < 1 / 3)
        return 'audio-volume-low-symbolic';
    if (volume < 2 / 3)
        return 'audio-volume-medium-symbolic';
    return 'audio-volume-high-symbolic';
}

export function formatPercent(volume) {
    // Translators: a volume level, e.g. "72%".
    return _('%d%%').replace('%d', Math.round(volume * 100)).replace('%%', '%');
}

export class VolumeRow extends PopupMenu.PopupBaseMenuItem {
    static {
        GObject.registerClass({
            Signals: {
                'volume-changed': {param_types: [GObject.TYPE_DOUBLE]},
                'mute-toggled': {},
            },
        }, this);
    }

    _init() {
        super._init({activate: false, style_class: 'soundmix-row'});

        this._name = '';
        this._volume = 0;
        this._muted = false;
        this._updating = false;
        this._dragging = false;

        this._icon = new St.Icon({
            style_class: 'soundmix-app-icon',
            icon_size: 32,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.add_child(this._icon);

        const body = verticalBox({
            x_expand: true,
            style_class: 'soundmix-row-body',
        });
        this.add_child(body);

        // Line 1: name · subtitle ················ 72%
        const header = new St.BoxLayout({style_class: 'soundmix-row-header'});
        this._nameLabel = new St.Label({
            style_class: 'soundmix-name',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._subtitleLabel = new St.Label({
            style_class: 'soundmix-subtitle',
            opacity: OPACITY_SECONDARY,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._percentLabel = new St.Label({
            style_class: 'soundmix-percent',
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.CENTER,
        });
        header.add_child(this._nameLabel);
        header.add_child(this._subtitleLabel);
        header.add_child(this._percentLabel);
        body.add_child(header);

        // Line 2: slider (with the meter right under it) · mute button
        const controls = new St.BoxLayout({style_class: 'soundmix-row-controls'});
        const track = verticalBox({
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._slider = createSlider(0);
        this._slider.x_expand = true;
        this._slider.connect('notify::value', () => this._onSliderChanged());
        this._slider.connect('drag-begin', () => (this._dragging = true));
        this._slider.connect('drag-end', () => {
            this._dragging = false;
            // Updates that came in during the drag left the knob alone.
            this._showVolume();
        });
        track.add_child(this._slider);

        const rtl = this.get_text_direction() === Clutter.TextDirection.RTL;
        this._meterFill = new St.Widget({
            style_class: 'soundmix-meter-fill',
            x_expand: true,
            y_expand: true,
            scale_x: 0,
        });
        this._meterFill.set_pivot_point(rtl ? 1 : 0, 0.5);
        this._meter = new St.Widget({
            style_class: 'soundmix-meter',
            layout_manager: new Clutter.BinLayout(),
            x_expand: true,
            visible: false,
        });
        this._meter.add_child(this._meterFill);
        track.add_child(this._meter);
        controls.add_child(track);

        this._muteIcon = new St.Icon({icon_size: 16});
        this._muteButton = new St.Button({
            style_class: 'soundmix-mute icon-button flat',
            // Keyboard users mute with M, Space or Enter on the row; keeping
            // the button out of the focus chain makes ↑/↓ move exactly one app
            // at a time.
            can_focus: false,
            child: this._muteIcon,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._muteButton.connect('clicked', () => this.emit('mute-toggled'));
        controls.add_child(this._muteButton);
        body.add_child(controls);

        addKeyHandler(this, symbol => this._onKeyPress(symbol));
        this._scroll = addScrollHandler(this, steps => this._nudge(steps * SCROLL_STEP));

        this._sync();
    }

    /**
     * Whether scrolling over the row changes its volume. Turn it off when the
     * wheel is needed for something else, such as scrolling a long list.
     */
    setScrollAdjusts(adjusts) {
        this._scroll.setEnabled(adjusts);
    }

    /** True while the user is holding the slider. */
    get dragging() {
        return this._dragging;
    }

    setIcon(gicon, symbolic = false) {
        this._icon.gicon = gicon;
        if (symbolic) {
            this._icon.icon_size = 16;
            this._icon.add_style_class_name('soundmix-symbolic-chip');
        }
    }

    setIconName(iconName) {
        this.setIcon(new Gio.ThemedIcon({name: iconName}), true);
    }

    setLabels(name, subtitle) {
        this._name = name;
        this._nameLabel.text = name;
        // Stays in the layout even when empty: it is what pushes the
        // percentage to the far edge.
        this._subtitleLabel.text = subtitle;
        this._sync();
    }

    setMaximum(maximum) {
        if (this._slider.maximum_value === maximum)
            return;
        this._updating = true;
        this._slider.maximum_value = maximum;
        this._slider.overdrive_start = 1;
        this._updating = false;
        this._showVolume();
    }

    setVolume(volume) {
        if (volume === this._volume)
            return;
        this._volume = volume;
        this._showVolume();
        this._sync();
    }

    // Moves the knob to the current volume, except under the user's hand:
    // the engine's echo of a drag arrives a little late and must not pull
    // the knob back.
    _showVolume() {
        if (this._dragging)
            return;
        const value = Math.min(this._volume, this._slider.maximum_value);
        if (this._slider.value === value)
            return;
        this._updating = true;
        this._slider.value = value;
        this._updating = false;
    }

    setMuted(muted) {
        if (muted === this._muted)
            return;
        this._muted = muted;
        this._sync();
    }

    setActive(active) {
        this._icon.opacity = active ? OPACITY_FULL : OPACITY_DIMMED;
        this._nameLabel.opacity = active ? OPACITY_FULL : OPACITY_SECONDARY;
    }

    /** Hides the meter; it comes back with the next peak. */
    hideMeter() {
        this._meter.visible = false;
        this._meterFill.remove_all_transitions();
        this._meterFill.scale_x = 0;
    }

    /** @param {number} peak 0 – 1 */
    setPeak(peak) {
        const target = this._muted ? 0 : Math.min(Math.max(peak, 0), 1);
        this._meter.visible = true;
        this._meterFill.remove_all_transitions();
        if (target >= this._meterFill.scale_x) {
            this._meterFill.scale_x = target; // instant attack
        } else {
            this._meterFill.ease({
                scale_x: target,
                duration: METER_RELEASE_MS,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        }
    }

    _onKeyPress(symbol) {
        const rtl = this.get_text_direction() === Clutter.TextDirection.RTL;
        switch (symbol) {
        case Clutter.KEY_m:
        case Clutter.KEY_M:
        case Clutter.KEY_space:
        case Clutter.KEY_Return:
        case Clutter.KEY_KP_Enter:
            this.emit('mute-toggled');
            return true;
        case Clutter.KEY_Left:
        case Clutter.KEY_KP_Left:
            this._nudge(rtl ? KEY_STEP : -KEY_STEP);
            return true;
        case Clutter.KEY_Right:
        case Clutter.KEY_KP_Right:
            this._nudge(rtl ? -KEY_STEP : KEY_STEP);
            return true;
        default:
            return false;
        }
    }

    _nudge(delta) {
        const value = this._slider.value + delta;
        this._slider.value = Math.min(Math.max(value, 0), this._slider.maximum_value);
    }

    _onSliderChanged() {
        if (this._updating)
            return;
        this._volume = this._slider.value;
        this._sync();
        this.emit('volume-changed', this._volume);
    }

    _sync() {
        const percent = formatPercent(this._volume);
        this._percentLabel.text = percent;
        this._muteIcon.icon_name = volumeIconName(this._volume, this._muted);

        this._slider.opacity = this._muted ? OPACITY_DIMMED : OPACITY_FULL;
        this._percentLabel.opacity = this._muted ? OPACITY_DIMMED : OPACITY_SECONDARY;

        // Translators: screen-reader text for a mute button, e.g. "Mute Firefox".
        this._muteButton.accessible_name = (this._muted ? _('Unmute %s') : _('Mute %s'))
            .replace('%s', this._name);
        this._slider.accessible_name = this._name;
        // Translators: screen-reader text for a row, e.g. "Firefox, 72%, muted".
        this.accessible_name = this._muted
            ? _('%s, %s, muted').replace('%s', this._name).replace('%s', percent)
            : _('%s, %s').replace('%s', this._name).replace('%s', percent);
    }
}
