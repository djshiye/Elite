// SPDX-License-Identifier: Apache-2.0
//
// Keeps GNOME's "microphone in use" icon honest while the level meters run.
//
// The SoundMix engine draws its meters by listening to what the speakers
// play, and GNOME counts every listening stream as a recording. GNOME 51 only
// shows the microphone icon while a microphone is really open, so a meter on
// its own is harmless. But when a volume tool that GNOME already ignores
// (its own Settings sound panel, pavucontrol) holds the microphone open for
// its level bar, opening the SoundMix popup would light the icon although
// nothing records.
//
// So the engine's meters join GNOME's list of ignored tools, and nothing
// else does. A meter is not recognised by what a stream calls itself, which
// any program could copy: the engine publishes the audio server's own numbers
// of the streams it opened (its MeterStreams property), and exactly those are
// ignored. The shell's own check still runs first, and any other recording,
// from any app, lights the icon as before.

import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const METER_APP_ID = 'io.github.djshiye.SoundMix';
// The shell's own exceptions (js/ui/status/volume.js).
const SHELL_EXCEPTIONS = ['org.gnome.VolumeControl', 'org.PulseAudio.pavucontrol'];
// The audio server shows a new meter a moment before the engine can put it on
// its list. For this long after the popup asks for levels, a stream with the
// engine's app id gets the benefit of the doubt, so the icon does not blink
// each time the popup opens. After that, only the engine's word counts.
const GRACE_MS = 400;
// At login, extensions load before the shell has built its sound controls.
const RETRY_MS = 500;
const RETRIES = 20;

export class MeterMicIndicatorFix {
    constructor(mixer) {
        this._mixer = mixer;
        this._slider = null;
        this._retryId = 0;
        this._graceId = 0;
        this._mixerId = mixer.connect('meter-streams-changed',
            () => this._slider?._maybeShowInput());

        if (this._install())
            return;
        let retriesLeft = RETRIES;
        this._retryId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, RETRY_MS, () => {
            if (!this._install() && --retriesLeft > 0)
                return GLib.SOURCE_CONTINUE;
            this._retryId = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        for (const id of [this._retryId, this._graceId]) {
            if (id)
                GLib.source_remove(id);
        }
        this._retryId = 0;
        this._graceId = 0;
        this._mixer.disconnect(this._mixerId);

        if (this._slider) {
            // Back to the shell's own method, and let it decide again.
            delete this._slider._maybeShowInput;
            this._slider._maybeShowInput();
            this._slider = null;
        }
    }

    // True when something other than GNOME's ignored tools and the engine's
    // own meters is recording.
    _somethingElseRecords(control) {
        const meters = new Set(this._mixer.meterStreams);
        const since = this._mixer.levelsWatchedSince;
        const graceLeft = since ? since + GRACE_MS - GLib.get_monotonic_time() / 1000 : 0;

        let waiting = false;
        for (const stream of control.get_source_outputs()) {
            const appId = stream.get_application_id();
            if (SHELL_EXCEPTIONS.includes(appId) || meters.has(stream.index))
                continue;
            if (appId !== METER_APP_ID || graceLeft <= 0)
                return true;
            waiting = true;
        }
        if (waiting && !this._graceId) {
            // Look again when the grace period is over, list or no list.
            this._graceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.ceil(graceLeft) + 1, () => {
                this._graceId = 0;
                this._slider?._maybeShowInput();
                return GLib.SOURCE_REMOVE;
            });
        }
        return false;
    }

    _install() {
        // The shell's microphone slider decides whether the icon shows. This
        // is private shell code, so check every step and leave it alone if a
        // future shell is built differently: the worst case is a stray icon.
        const slider = Main.panel.statusArea.quickSettings?._volumeInput?._input;
        const fits = slider &&
            typeof slider._maybeShowInput === 'function' &&
            typeof slider._sync === 'function' &&
            typeof slider._showInput === 'boolean' &&
            typeof slider._control?.get_source_outputs === 'function' &&
            !Object.hasOwn(slider, '_maybeShowInput');
        if (!fits)
            return false;

        const fix = this;
        const shellDecides = slider._maybeShowInput;
        slider._maybeShowInput = function () {
            shellDecides.call(this);
            if (this._showInput && !fix._somethingElseRecords(this._control)) {
                this._showInput = false;
                this._sync();
            }
        };
        slider._maybeShowInput();
        this._slider = slider;
        return true;
    }
}
