// SPDX-License-Identifier: Apache-2.0
//
// Where the popup gets its data.
//
//   EngineSource — the SoundMix Rust engine over D-Bus (preferred; adds meters)
//   GvcSource    — GNOME Shell's own mixer control (always there; no meters)
//
// `Mixer` picks the engine whenever it is on the bus with a compatible API and
// silently falls back to GvcSource otherwise, so the popup always works. It
// hands the UI one entry per app, not one per stream.
// Every D-Bus call here is asynchronous: nothing may block the shell.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gvc from 'gi://Gvc';

import * as Signals from 'resource:///org/gnome/shell/misc/signals.js';
import * as Volume from 'resource:///org/gnome/shell/ui/status/volume.js';

import {LevelTracker, MAX_VOLUME, clampVolume, groupStreams} from './grouping.js';

export {MAX_VOLUME};
export const BUS_NAME = 'io.github.djshiye.SoundMix';
export const OBJECT_PATH = '/io/github/djshiye/SoundMix';
export const INTERFACE = 'io.github.djshiye.SoundMix.Mixer1';
export const API_VERSION = 1;

/** Why the engine is, or is not, in use. */
export const EngineState = Object.freeze({
    CONNECTED: 'connected',
    MISSING: 'missing', // never seen on the bus
    OUTDATED: 'outdated', // on the bus, but speaks another API version
    CRASHED: 'crashed', // was connected, then left the bus
});

// Dragging a slider fires far more often than the engine needs.
const WRITE_INTERVAL_MS = 30;
// How long a volume the user just set wins over what the engine reports. The
// engine's answer to an earlier step arrives while the next one is on its way;
// without this, fast wheel steps would be lost.
const HOLD_MS = 300;
const OUTPUT_ID = 0;
const OUTPUT_HOLD = Symbol('output');
// The engine opens one meter per stream it shows; this is far more than it lists.
const MAX_METER_STREAMS = 512;

/**
 * @typedef {import('./grouping.js').StreamInfo} StreamInfo
 * @typedef {import('./grouping.js').AppInfo} AppInfo
 *
 * @typedef {object} OutputInfo
 * @property {string} description
 * @property {number} volume
 * @property {boolean} muted
 */

// ---------------------------------------------------------------------------

// Signals: changed · output-changed
class GvcSource extends Signals.EventEmitter {
    constructor(control) {
        super();
        this._control = control;
        this._streams = new Map(); // id → {stream, handlerIds}
        this._sink = null;
        this._sinkIds = [];
        this._controlIds = [
            control.connect('state-changed', () => {
                this._reload();
                this._trackSink();
            }),
            control.connect('stream-added', (_c, id) => this._add(id, true)),
            control.connect('stream-removed', (_c, id) => this._remove(id, true)),
            control.connect('default-sink-changed', () => this._trackSink()),
        ];
        this._reload();
        this._trackSink();
    }

    /** @returns {StreamInfo[]} */
    get streams() {
        return [...this._streams.values()].map(({stream}) => this._describe(stream));
    }

    /** @returns {OutputInfo|null} */
    get output() {
        if (!this._sink)
            return null;
        // get_port() logs a critical on devices that have no ports at all.
        const port = this._sink.get_ports().length > 0 ? this._sink.get_port() : null;
        return {
            description: port?.human_port || this._sink.get_description() || '',
            volume: this._sink.volume / this._control.get_vol_max_norm(),
            muted: this._sink.is_muted,
        };
    }

    setAppVolume(app, volume) {
        for (const id of app.streamIds)
            this._setStreamVolume(this._streams.get(id)?.stream, volume);
    }

    setAppMute(app, muted) {
        for (const id of app.streamIds)
            this._streams.get(id)?.stream.change_is_muted(muted);
    }

    setOutputVolume(volume) {
        this._setStreamVolume(this._sink, volume);
    }

    setOutputMute(muted) {
        this._sink?.change_is_muted(muted);
    }

    destroy() {
        this._controlIds.forEach(id => this._control.disconnect(id));
        this._controlIds = [];
        this._untrackSink();
        for (const id of [...this._streams.keys()])
            this._remove(id, false);
    }

    _setStreamVolume(stream, volume) {
        if (!stream)
            return;
        stream.volume = Math.round(clampVolume(volume) * this._control.get_vol_max_norm());
        stream.push_volume();
    }

    _reload() {
        for (const id of [...this._streams.keys()])
            this._remove(id, false);
        if (this._control.get_state() === Gvc.MixerControlState.READY) {
            for (const stream of this._control.get_sink_inputs())
                this._add(stream.id, false);
        }
        this.emit('changed');
    }

    _add(id, announce) {
        if (this._streams.has(id))
            return;
        const stream = this._control.lookup_stream_id(id);
        if (!(stream instanceof Gvc.MixerSinkInput) || stream.is_event_stream)
            return;

        const handlerIds = ['volume', 'is-muted', 'name', 'description', 'icon-name']
            .map(prop => stream.connect(`notify::${prop}`, () => this.emit('changed')));
        this._streams.set(id, {stream, handlerIds});
        if (announce)
            this.emit('changed');
    }

    _remove(id, announce) {
        const entry = this._streams.get(id);
        if (!entry)
            return;
        entry.handlerIds.forEach(h => entry.stream.disconnect(h));
        this._streams.delete(id);
        if (announce)
            this.emit('changed');
    }

    /** @returns {StreamInfo} */
    _describe(stream) {
        const appName = stream.get_name() || '';
        return {
            id: stream.id,
            appKey: stream.get_application_id() || appName.toLowerCase(),
            appId: stream.get_application_id() || '',
            appName,
            iconName: stream.get_icon_name() || '',
            title: stream.get_description() || '',
            volume: stream.volume / this._control.get_vol_max_norm(),
            muted: stream.is_muted,
            // Gvc does not say whether a sink input is paused.
            active: true,
        };
    }

    _untrackSink() {
        this._sinkIds.forEach(id => this._sink.disconnect(id));
        this._sinkIds = [];
        this._sink = null;
    }

    _trackSink() {
        this._untrackSink();
        this._sink = this._control.get_state() === Gvc.MixerControlState.READY
            ? this._control.get_default_sink() : null;
        if (this._sink) {
            this._sinkIds = ['volume', 'is-muted', 'port'].map(prop =>
                this._sink.connect(`notify::${prop}`, () => this.emit('output-changed')));
        }
        this.emit('output-changed');
    }
}

// ---------------------------------------------------------------------------

function unpackDict(dict) {
    const out = {};
    for (const [key, value] of Object.entries(dict))
        out[key] = value instanceof GLib.Variant ? value.recursiveUnpack() : value;
    return out;
}

/** @returns {StreamInfo|null} */
function streamFromDict(dict) {
    const d = unpackDict(dict);
    if (!Number.isInteger(d.id))
        return null;
    const appName = typeof d.app_name === 'string' ? d.app_name : '';
    return {
        id: d.id,
        appKey: typeof d.app_key === 'string' && d.app_key ? d.app_key : appName.toLowerCase(),
        appId: typeof d.app_id === 'string' ? d.app_id : '',
        appName,
        iconName: typeof d.icon_name === 'string' ? d.icon_name : '',
        title: typeof d.title === 'string' ? d.title : '',
        volume: clampVolume(d.volume),
        muted: d.muted === true,
        active: d.active !== false,
    };
}

/** @returns {OutputInfo|null} */
function outputFromDict(dict) {
    const d = unpackDict(dict);
    // No audio server, or no output device: the engine sends an empty record.
    if (typeof d.volume !== 'number')
        return null;
    const text = value => typeof value === 'string' ? value : '';
    return {
        description: text(d.description) || text(d.name),
        volume: clampVolume(d.volume),
        muted: d.muted === true,
    };
}

// Local promise wrappers, so the extension does not patch Gio for everyone.
function newEngineProxy(cancellable) {
    return new Promise((resolve, reject) => {
        Gio.DBusProxy.new_for_bus(
            Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, null,
            BUS_NAME, OBJECT_PATH, INTERFACE, cancellable, (_source, result) => {
                try {
                    resolve(Gio.DBusProxy.new_for_bus_finish(result));
                } catch (e) {
                    reject(e);
                }
            });
    });
}

function callAsync(proxy, method, parameters, cancellable) {
    return new Promise((resolve, reject) => {
        proxy.call(method, parameters, Gio.DBusCallFlags.NO_AUTO_START, 2000,
            cancellable, (_source, result) => {
                try {
                    resolve(proxy.call_finish(result));
                } catch (e) {
                    reject(e);
                }
            });
    });
}

// Signals: changed · output-changed · levels(pairs) · state-changed ·
// meter-streams-changed
class EngineSource extends Signals.EventEmitter {
    constructor() {
        super();
        this.state = EngineState.MISSING;
        this._streams = new Map(); // id → StreamInfo
        this._output = null;
        this._proxy = null;
        this._signalId = 0;
        this._propertiesId = 0;
        this._cancellable = null;
        this._wantLevels = false;
        this._levelsSince = 0;
        this._writes = new Map(); // what → [method, GLib.Variant]
        this._writeId = 0;
        this._holds = new Map(); // app key or OUTPUT_HOLD → volume
        this._muteHolds = new Map(); // app key or OUTPUT_HOLD → muted
        this._holdId = 0;

        // AUTO_START lets D-Bus activation launch the engine when it is
        // installed; without a service file it is a no-op.
        this._watchId = Gio.bus_watch_name(
            Gio.BusType.SESSION, BUS_NAME, Gio.BusNameWatcherFlags.AUTO_START,
            () => this._onAppeared().catch(e => this._fail(e)),
            () => this._onVanished());
    }

    /** @returns {StreamInfo[]} */
    get streams() {
        if (this._holds.size === 0 && this._muteHolds.size === 0)
            return [...this._streams.values()];
        return [...this._streams.values()].map(stream => {
            const volume = this._holds.get(stream.appKey);
            const muted = this._muteHolds.get(stream.appKey);
            if (volume === undefined && muted === undefined)
                return stream;
            return {
                ...stream,
                volume: volume ?? stream.volume,
                muted: muted ?? stream.muted,
            };
        });
    }

    /** @returns {OutputInfo|null} */
    get output() {
        const volume = this._holds.get(OUTPUT_HOLD);
        const muted = this._muteHolds.get(OUTPUT_HOLD);
        if (!this._output || (volume === undefined && muted === undefined))
            return this._output;
        return {
            ...this._output,
            volume: volume ?? this._output.volume,
            muted: muted ?? this._output.muted,
        };
    }

    setAppVolume(app, volume) {
        volume = clampVolume(volume);
        this._hold(app.key, volume);
        this._write(`volume:${app.key}`, 'SetAppVolume',
            new GLib.Variant('(sd)', [app.key, volume]));
    }

    setAppMute(app, muted) {
        // Held like a volume, so a second press before the engine's echo
        // toggles back instead of sending the same state again.
        this._hold(app.key, muted, this._muteHolds);
        this.emit('changed');
        this._call('SetAppMute', new GLib.Variant('(sb)', [app.key, muted]));
    }

    setOutputVolume(volume) {
        volume = clampVolume(volume);
        this._hold(OUTPUT_HOLD, volume);
        this._write('output', 'SetOutputVolume', new GLib.Variant('(d)', [volume]));
    }

    setOutputMute(muted) {
        this._hold(OUTPUT_HOLD, muted, this._muteHolds);
        this.emit('output-changed');
        this._call('SetOutputMute', new GLib.Variant('(b)', [muted]));
    }

    /**
     * The audio server's own numbers of the recording streams the engine has
     * open for its level meters (the engine's MeterStreams property).
     *
     * @returns {number[]}
     */
    get meterStreams() {
        const value = this._proxy?.get_cached_property('MeterStreams');
        if (value?.get_type_string() !== 'au')
            return [];
        return value.deepUnpack().slice(0, MAX_METER_STREAMS);
    }

    /** When this client last asked for levels (monotonic ms), 0 if it is not asking. */
    get levelsWatchedSince() {
        return this._wantLevels ? this._levelsSince : 0;
    }

    watchLevels(enable) {
        if (this._wantLevels === enable)
            return;
        this._wantLevels = enable;
        this._levelsSince = GLib.get_monotonic_time() / 1000;
        // Optional in the API: an engine without meters just returns an error.
        this._call('WatchLevels', new GLib.Variant('(b)', [enable]), true);
    }

    destroy() {
        if (this._wantLevels && this._proxy) {
            // Fire and forget, on purpose without the cancellable: the
            // teardown below cancels it, and the engine must still hear this.
            this._proxy.call('WatchLevels', new GLib.Variant('(b)', [false]),
                Gio.DBusCallFlags.NO_AUTO_START, 2000, null, null);
        }
        this._wantLevels = false;
        if (this._watchId)
            Gio.bus_unwatch_name(this._watchId);
        this._watchId = 0;
        this._teardown();
    }

    // Remembers what the user just set, and lets go of it shortly after the
    // last change so the engine's view takes over again.
    _hold(what, value, holds = this._holds) {
        holds.set(what, value);
        if (this._holdId)
            GLib.source_remove(this._holdId);
        this._holdId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, HOLD_MS, () => {
            this._holdId = 0;
            this._holds.clear();
            this._muteHolds.clear();
            this.emit('changed');
            this.emit('output-changed');
            return GLib.SOURCE_REMOVE;
        });
    }

    // Queues a call; a newer value for the same thing replaces an older one.
    _write(what, method, parameters) {
        this._writes.set(what, [method, parameters]);
        if (this._writeId)
            return;
        this._writeId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, WRITE_INTERVAL_MS, () => {
            this._writeId = 0;
            for (const [queuedMethod, queuedParameters] of this._writes.values())
                this._call(queuedMethod, queuedParameters);
            this._writes.clear();
            return GLib.SOURCE_REMOVE;
        });
    }

    _call(method, parameters, quiet = false) {
        if (!this._proxy)
            return;
        this._proxy.call(method, parameters, Gio.DBusCallFlags.NO_AUTO_START, 2000,
            this._cancellable, (proxy, result) => {
                try {
                    proxy.call_finish(result);
                } catch (e) {
                    if (!quiet && !e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                        console.warn(`SoundMix: ${method} failed: ${e.message}`);
                }
            });
    }

    async _onAppeared() {
        this._teardown();
        const cancellable = this._cancellable = new Gio.Cancellable();

        const proxy = await newEngineProxy(cancellable);

        const version = proxy.get_cached_property('ApiVersion')?.unpack();
        if (version !== API_VERSION) {
            this._setState(EngineState.OUTDATED);
            return;
        }

        // Listen before asking for the snapshot, and apply what was heard on
        // top of it. Without this, a stream that starts or ends between the
        // engine's two answers is lost until the engine restarts. GDBus does
        // not promise to hand over replies and signals in the order they
        // came, so everything heard is replayed: a removal is final, and an
        // update that turns out to be older than the snapshot is corrected
        // by the engine's next one.
        let pending = [];
        this._proxy = proxy;
        this._signalId = proxy.connect('g-signal', (_p, _sender, name, params) => {
            if (pending)
                pending.push([name, params]);
            else
                this._onSignal(name, params);
        });
        const [streamsReply, outputReply] = await Promise.all([
            callAsync(proxy, 'GetStreams', null, cancellable),
            callAsync(proxy, 'GetOutput', null, cancellable),
        ]);
        if (cancellable.is_cancelled())
            return;

        const [dicts] = streamsReply.deepUnpack();
        for (const stream of dicts.map(streamFromDict)) {
            if (stream)
                this._streams.set(stream.id, stream);
        }
        this._output = outputFromDict(outputReply.deepUnpack()[0]);
        const replay = pending;
        pending = null;
        for (const [name, params] of replay)
            this._onSignal(name, params, false);

        this._propertiesId = proxy.connect('g-properties-changed', (_p, changed) => {
            if (changed.lookup_value('MeterStreams', null))
                this.emit('meter-streams-changed');
        });
        if (this._wantLevels) {
            // The meter grace period (see micIndicator.js) starts when the
            // engine is really asked, not when the popup first wanted it.
            this._levelsSince = GLib.get_monotonic_time() / 1000;
            this._call('WatchLevels', new GLib.Variant('(b)', [true]), true);
        }
        this._setState(EngineState.CONNECTED);
    }

    _onVanished() {
        // Once it has been seen and lost, it stays "stopped" until it returns.
        const wasSeen = this.state === EngineState.CONNECTED ||
            this.state === EngineState.CRASHED;
        this._teardown();
        this._setState(wasSeen ? EngineState.CRASHED : EngineState.MISSING);
    }

    _fail(error) {
        if (error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
            return;
        console.warn(`SoundMix: could not talk to the engine: ${error.message}`);
        // "Stopped" (with a Restart button) only for an engine that ran.
        const wasSeen = this.state === EngineState.CONNECTED ||
            this.state === EngineState.CRASHED;
        this._teardown();
        this._setState(wasSeen ? EngineState.CRASHED : EngineState.MISSING);
    }

    _teardown() {
        this._cancellable?.cancel();
        this._cancellable = null;
        for (const id of [this._writeId, this._holdId]) {
            if (id)
                GLib.source_remove(id);
        }
        this._writeId = 0;
        this._holdId = 0;
        this._writes.clear();
        this._holds.clear();
        this._muteHolds.clear();
        if (this._proxy && this._signalId)
            this._proxy.disconnect(this._signalId);
        if (this._proxy && this._propertiesId)
            this._proxy.disconnect(this._propertiesId);
        this._signalId = 0;
        this._propertiesId = 0;
        this._proxy = null;
        this._streams.clear();
        this._output = null;
    }

    _setState(state) {
        if (this.state === state && state !== EngineState.CONNECTED)
            return;
        this.state = state;
        this.emit('state-changed');
    }

    _onSignal(name, params, live = true) {
        switch (name) {
        case 'StreamAdded':
        case 'StreamChanged': {
            const stream = streamFromDict(params.deepUnpack()[0]);
            if (!stream)
                break;
            this._streams.set(stream.id, stream);
            this.emit('changed');
            break;
        }
        case 'StreamRemoved': {
            const [id] = params.deepUnpack();
            if (this._streams.delete(id))
                this.emit('changed');
            break;
        }
        case 'OutputChanged':
            this._output = outputFromDict(params.deepUnpack()[0]);
            this.emit('output-changed');
            break;
        case 'Levels': {
            // The engine sends levels to everyone. Unpacking them 30 times a
            // second while the popup is closed would be wasted work.
            if (!live || !this._wantLevels)
                break;
            const [pairs] = params.deepUnpack();
            this.emit('levels', pairs);
            break;
        }
        }
    }
}

// ---------------------------------------------------------------------------

/**
 * The one object the UI talks to.
 *
 * Signals: apps-changed · output-changed · engine-state-changed ·
 *          levels(Map app key→peak, output peak or null) · meter-streams-changed
 */
export class Mixer extends Signals.EventEmitter {
    constructor() {
        super();
        this._gvc = new GvcSource(Volume.getMixerControl());
        this._engine = new EngineSource();
        this._active = this._gvc;
        this._apps = null; // built on demand
        this._levels = new LevelTracker();
        this._appsChangedId = 0;

        for (const source of [this._gvc, this._engine]) {
            source.connect('changed', () => {
                if (source === this._active)
                    this._appsChanged();
            });
            source.connect('output-changed', () => this.emit('output-changed'));
        }
        this._engine.connect('levels', (_s, pairs) => this._onLevels(pairs));
        this._engine.connect('meter-streams-changed', () => this.emit('meter-streams-changed'));
        this._engine.connect('state-changed', () => {
            this._active = this._engine.state === EngineState.CONNECTED ? this._engine : this._gvc;
            this._levels.clear();
            this.emit('engine-state-changed');
            this.emit('meter-streams-changed');
            this._appsChanged();
            this.emit('output-changed');
        });
    }

    get engineState() {
        return this._engine.state;
    }

    /** @returns {AppInfo[]} one entry per app that has audio streams */
    get apps() {
        this._apps ??= groupStreams(this._active.streams);
        return this._apps;
    }

    /** @returns {AppInfo|undefined} */
    app(key) {
        return this.apps.find(app => app.key === key);
    }

    setAppVolume(key, volume) {
        const app = this.app(key);
        if (app)
            this._active.setAppVolume(app, volume);
    }

    setAppMute(key, muted) {
        const app = this.app(key);
        if (app)
            this._active.setAppMute(app, muted);
    }

    // The output comes from the same place as the apps, so the popup and the
    // mixer window always agree. The shell's own mixer is the fallback.
    get _outputSource() {
        return this._active === this._engine && this._engine.output ? this._engine : this._gvc;
    }

    /** @returns {OutputInfo|null} the default output device, if there is one */
    get output() {
        return this._outputSource.output;
    }

    setOutputVolume(volume) {
        this._outputSource.setOutputVolume(volume);
    }

    setOutputMute(muted) {
        this._outputSource.setOutputMute(muted);
    }

    watchLevels(enable) {
        // The engine does not repeat a level that stays the same, so a level
        // kept from before the popup closed would stay up when it opens.
        this._levels.clear();
        this._engine.watchLevels(enable);
    }

    /** @returns {number[]} the engine's own meter streams, see EngineSource */
    get meterStreams() {
        return this._engine.meterStreams;
    }

    get levelsWatchedSince() {
        return this._engine.levelsWatchedSince;
    }

    /** Asks the session bus to start the engine again (after a crash). */
    restartEngine() {
        Gio.DBus.session.call(
            'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
            'StartServiceByName', new GLib.Variant('(su)', [BUS_NAME, 0]),
            null, Gio.DBusCallFlags.NONE, 5000, null, (connection, result) => {
                try {
                    connection.call_finish(result);
                } catch (e) {
                    console.warn(`SoundMix: could not restart the engine: ${e.message}`);
                }
            });
    }

    destroy() {
        if (this._appsChangedId)
            GLib.source_remove(this._appsChangedId);
        this._appsChangedId = 0;
        this._gvc.destroy();
        this._engine.destroy();
    }

    // One volume step on an app with several streams changes each of them,
    // and each change used to rebuild the whole list. Changes that come in
    // together now cause one rebuild, on the next turn of the main loop.
    _appsChanged() {
        this._apps = null;
        if (this._appsChangedId)
            return;
        this._appsChangedId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            this._appsChangedId = 0;
            this.emit('apps-changed');
            return GLib.SOURCE_REMOVE;
        });
    }

    _onLevels(pairs) {
        const apps = this.apps;
        this._levels.keepOnly([OUTPUT_ID, ...apps.flatMap(app => app.streamIds)]);
        const seen = this._levels.update(pairs);

        const peaks = new Map();
        for (const app of apps) {
            if (app.streamIds.some(id => seen.has(id)))
                peaks.set(app.key, this._levels.peakOf(app.streamIds));
        }
        this.emit('levels', peaks,
            seen.has(OUTPUT_ID) ? this._levels.peakOf([OUTPUT_ID]) : null);
    }
}
