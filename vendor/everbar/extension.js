// SPDX-License-Identifier: GPL-2.0-or-later
// Everbar: the entry point GNOME Shell loads.
//
// Everbar is made of parts that don't know each other. Each one is loaded, turned on and
// turned off on its own, inside its own try/catch: a fault in one never takes another down.
//
//   part            folder            class           does
//   bar             bar/              Bar             the panel, taskbar and window previews
//   desktop-tweaks  desktop-tweaks/   DesktopTweaks   shows, hides and moves parts of GNOME
//   window-memory   window-memory/    WindowMemory    puts windows back where they were
//   extension-menu  extension-menu/   ExtensionMenu   a menu on the bar that turns extensions on and off
//   keep-awake      keep-awake/       KeepAwake       a switch that keeps the screen on
//   window-snap     window-snap/      WindowSnap      windows snap to corners and zones
//   system-monitor  system-monitor/   SystemMonitor   processor, memory and temperature on the bar
//   desktop-icons   desktop-icons/    DesktopIcons    the files of the Desktop folder on the desktop
//
// The contract: index.js exports the class. `new Part(settings, host)`, then enable() and
// disable(), which must leave GNOME exactly as it was, and may be called again and again
// (GNOME turns extensions off for the lock screen). host.runs(id) says if another part is on,
// host.uuid is this extension; host.openPreferences() opens the settings window. importSettings.js exports
// importSettings(settings), which brings over the settings of the extension the part replaces,
// and returns false if a person had that extension switched off in its own settings. A part that takes over from
// none (isNew) has no such file.
//
// Only the parts a person has on are loaded, before GNOME turns Everbar on. One that is switched on later is
// loaded then.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {ExtensionState} from 'resource:///org/gnome/shell/misc/extensionUtils.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {conflictOf} from './shared/conflicts.js';
import {keptSettings} from './shared/settings.js';

// later: has nothing on the bar, so it may start a moment after it.
const PARTS = [
    {id: 'bar', name: 'Bar', schema: ''},
    // Leaves GNOME's top bar alone while Everbar's bar is there, so it starts again when that comes or goes.
    {id: 'desktop-tweaks', name: 'DesktopTweaks', schema: '.desktop-tweaks', after: 'bar', later: true},
    {id: 'window-memory', name: 'WindowMemory', schema: '.window-memory', later: true},
    {id: 'extension-menu', name: 'ExtensionMenu', schema: '.extension-menu'},
    {id: 'keep-awake', name: 'KeepAwake', schema: '.keep-awake', isNew: true},
    {id: 'window-snap', name: 'WindowSnap', schema: '.window-snap', isNew: true, later: true},
    {id: 'system-monitor', name: 'SystemMonitor', schema: '.system-monitor', isNew: true},
    {id: 'desktop-icons', name: 'DesktopIcons', schema: '.desktop-icons', isNew: true, later: true},
];

const SCHEMA = 'org.gnome.shell.extensions.everbar';

async function load(id, file, name) {
    try {
        return (await import(`./${id}/${file}.js`))[name] ?? null;
    } catch (e) {
        console.error(`Everbar: ${id}/${file}.js could not be loaded: ${e}\n${e?.stack ?? ''}`);
        return null;
    }
}

// Each file at most once. `undefined` until then, null when it could not be loaded.
async function loadPart(part, {off, imported}) {
    if (part.importSettings === undefined && !part.isNew && !imported.includes(part.id))
        part.importSettings = await load(part.id, 'importSettings', 'importSettings');
    if (part.Class === undefined && !off.includes(part.id))
        part.Class = await load(part.id, 'index', part.name);
}

const isLoaded = (part, {off, imported}) => (part.Class !== undefined || off.includes(part.id)) &&
    (part.importSettings !== undefined || part.isNew || imported.includes(part.id));

const wishes = settings => ({off: settings.get_strv('parts-off'), imported: settings.get_strv('imported')});

// The same as the extension's own getSettings(), which there is no extension for yet.
function readSettings() {
    const dir = Gio.File.new_for_uri(import.meta.url).get_parent().get_child('schemas');
    const system = Gio.SettingsSchemaSource.get_default();
    const source = dir.query_exists(null) ? Gio.SettingsSchemaSource.new_from_directory(dir.get_path(), system, false) : system;
    return new Gio.Settings({settings_schema: source.lookup(SCHEMA, true)});
}

try {
    const wish = wishes(keptSettings(SCHEMA, readSettings));
    for (const part of PARTS)
        await loadPart(part, wish);
} catch (e) {
    // enable() loads what is missing.
    console.error(`Everbar: the settings could not be read yet: ${e}\n${e?.stack ?? ''}`);
}

export default class Everbar extends Extension {
    enable() {
        this._settings = this._settingsOf({schema: ''});
        this._running = new Map();
        this._host = {
            runs: id => this._running?.has(id) ?? false,
            uuid: this.uuid,
            openPreferences: () => this.openPreferences(),
        };
        // As a rule everything is there by now.
        if (this._load(() => this._begin()))
            this._begin();
    }

    /** Whether all parts that are on are loaded. If not, `then` runs once they are, unless Everbar is off by then. */
    _load(then) {
        const wish = wishes(this._settings);
        const missing = PARTS.filter(p => !isLoaded(p, wish));
        if (!missing.length)
            return true;
        const running = this._running;
        (async () => {
            for (const part of missing)
                await loadPart(part, wish);
            if (this._running === running)
                then();
        })().catch(e => console.error(`Everbar: ${e}\n${e?.stack ?? ''}`));
        return false;
    }

    _begin() {
        for (const part of PARTS)
            this._import(part);
        this._sync();
        this._settings.connectObject('changed::parts-off', () => this._sync(), this);
        // The extensions Everbar stands in for: never two of them at the same job.
        global.settings.connectObject(
            'changed::enabled-extensions', () => this._sync(),
            'changed::disabled-extensions', () => this._sync(), this);
        Main.extensionManager.connectObject('extension-state-changed', (_m, ext) => {
            if (PARTS.some(p => conflictOf(p.id, [ext.uuid])))
                this._sync();
        }, this);
    }

    disable() {
        Main.extensionManager.disconnectObject(this);
        global.settings.disconnectObject(this);
        this._settings.disconnectObject(this);
        this._startNext(false);
        for (const part of [...PARTS].reverse())
            this._stop(part);
        this._running = null;
        this._host = null;
        this._settings = null;
    }

    _settingsOf(part) {
        const id = `${this.metadata['settings-schema']}${part.schema}`;
        return keptSettings(id, () => this.getSettings(id));
    }

    // Once per part, ever: the settings of the extension it replaces.
    _import(part) {
        const done = this._settings.get_strv('imported');
        if (!part.importSettings || done.includes(part.id))
            return;
        try {
            if (part.importSettings(this._settingsOf(part)) === false)
                this._settings.set_strv('parts-off', [...new Set([...this._settings.get_strv('parts-off'), part.id])]);
        } catch (e) {
            // Not marked as done, so the next login tries again.
            console.error(`Everbar: the old settings for ${part.id} could not be brought over: ${e}\n${e?.stack ?? ''}`);
            return;
        }
        this._settings.set_strv('imported', [...done, part.id]);
    }

    _sync() {
        this._load(() => this._sync());
        const off = this._settings.get_strv('parts-off');
        const others = this._activeExtensions();
        const waiting = [];
        const wanted = new Set();
        for (const part of PARTS) {
            const conflict = conflictOf(part.id, others);
            if (conflict)
                waiting.push(`${part.id}=${conflict}`);
            if (part.Class && !off.includes(part.id) && !conflict)
                wanted.add(part.id);
        }
        const hadBar = this._running.has('bar');
        const isChanging = id => wanted.has(id) !== this._running.has(id);
        for (const part of [...PARTS].reverse()) {
            if (!wanted.has(part.id) || (part.after && isChanging(part.after)))
                this._stop(part);
        }
        // What is on the bar comes now, in the usual order beside other extensions' icons. The others each get a turn
        // of their own: clicks and keys don't have to wait for all of them.
        const starting = PARTS.filter(p => wanted.has(p.id) && !this._running.has(p.id));
        for (const part of starting.filter(p => !p.later))
            this._start(part);
        this._waiting = starting.filter(p => p.later);
        this._startNext(this._waiting.length > 0);
        // Extensions with something on the bar look for it when an extension went on or off. GNOME tells them,
        // except when only the bar did.
        const self = Main.extensionManager.lookup(this.uuid);
        if (self?.state === ExtensionState.ACTIVE && hadBar !== this._running.has('bar'))
            Main.extensionManager.emit('extension-state-changed', self);
        // The settings window says which part waits for which extension.
        if (this._settings.get_strv('parts-waiting').join() !== waiting.join())
            this._settings.set_strv('parts-waiting', waiting);
    }

    // Extensions that are on, that GNOME is about to turn on, or that are not quite off yet. The system can have
    // some of its own that are on without being on the person's list (Ubuntu has its dock there). One that should be
    // on but failed, is for another GNOME or was just removed does nobody's job.
    _activeExtensions() {
        const disabled = global.settings.get_strv('disabled-extensions');
        const enabled = global.settings.get_boolean('disable-user-extensions')
            ? [] : global.settings.get_strv('enabled-extensions');
        enabled.push(...Main.sessionMode.enabledExtensions);
        const {OUT_OF_DATE, ERROR, UNINSTALLED} = ExtensionState;
        const RUNNING = [ExtensionState.ACTIVE, ExtensionState.ACTIVATING, ExtensionState.DEACTIVATING];
        return Main.extensionManager.getUuids().filter(uuid => {
            const state = Main.extensionManager.lookup(uuid)?.state;
            return RUNNING.includes(state) ||
                (enabled.includes(uuid) && !disabled.includes(uuid) && ![OUT_OF_DATE, ERROR, UNINSTALLED].includes(state));
        });
    }

    _startNext(on) {
        if (!on && this._next) {
            GLib.source_remove(this._next);
            this._next = 0;
        }
        if (!on || this._next)
            return;
        this._next = GLib.idle_add(GLib.PRIORITY_HIGH_IDLE, () => {
            const part = this._waiting.shift();
            if (part)
                this._start(part);
            if (this._waiting.length)
                return GLib.SOURCE_CONTINUE;
            this._next = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    _start(part) {
        if (this._running.has(part.id))
            return;
        try {
            const running = new part.Class(this._settingsOf(part), this._host);
            this._running.set(part.id, running);
            running.enable();
        } catch (e) {
            console.error(`Everbar: ${part.id} could not start: ${e}\n${e?.stack ?? ''}`);
            this._stop(part);
        }
    }

    _stop(part) {
        const running = this._running.get(part.id);
        if (!running)
            return;
        this._running.delete(part.id);
        try {
            running.disable();
        } catch (e) {
            console.error(`Everbar: ${part.id} did not stop cleanly: ${e}\n${e?.stack ?? ''}`);
        }
    }
}
