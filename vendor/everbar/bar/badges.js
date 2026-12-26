// SPDX-License-Identifier: GPL-2.0-or-later
// The number and the progress bar on an app's icon: unread notifications, and what apps tell the desktop over
// D-Bus (com.canonical.Unity.LauncherEntry, which Files, Firefox, Telegram and others use).
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {appIdOf, badgeText, ownerOf, readUpdate} from './launcherEntry.js';

const IFACE = 'com.canonical.Unity.LauncherEntry';
const MAX_APPS = 64;
// Apps look for this name before they send anything (Telegram does, and every app that uses libunity).
const UNITY = 'com.canonical.Unity';

const Progress = GObject.registerClass(class EverbarProgress extends St.Widget {
    _init() {
        super._init({
            style_class: 'everbar-progress', x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.FILL, y_align: Clutter.ActorAlign.END,
        });
        this._fill = new St.Widget({style_class: 'everbar-progress-fill'});
        this.add_child(this._fill);
        this.fraction = 0;
    }

    vfunc_allocate(box) {
        this.set_allocation(box);
        const width = (box.x2 - box.x1) * this.fraction;
        this._fill.allocate(new Clutter.ActorBox({x1: 0, y1: 0, x2: Math.max(box.y2 - box.y1, width), y2: box.y2 - box.y1}));
    }

    set(fraction) {
        if (fraction === this.fraction)
            return;
        this.fraction = fraction;
        this.queue_relayout();
    }
});

export class Badges {
    constructor(options, apps) {
        this.options = options;
        this._apps = apps;
        this._seen = new Map();         // app id -> how many of its notifications the person has seen
        this.scope = new Scope();
        this._listeners = new Set();
        this._entries = new Map();      // app id -> {sender, count, progress, urgent}
        this._watches = new Map();      // sender -> bus watch id
        this._changed = this.scope.beforeRedraw(() => {
            this._look();
            for (const l of [...this._listeners])
                l();
        });

        const {messageTray} = Main;
        this.scope.connect(messageTray, 'source-added', (_t, source) => this._followSource(source),
            'source-removed', (_t, source) => {
                this.scope.release(source);
                this._changed();
            });
        // Going to an app is looking at what it had to say.
        apps.onFocus(this.scope, () => {
            if (this._look())
                this._changed();
        });
        for (const source of messageTray.getSources())
            this._followSource(source);

        const bus = Gio.DBus.session;
        const id = bus.signal_subscribe(null, IFACE, 'Update', null, null, Gio.DBusSignalFlags.NONE,
            (_c, sender, _path, _iface, _signal, params) => this._onUpdate(sender, params));
        this.scope.add(() => bus.signal_unsubscribe(id));
        // Only while nobody else has it, and whoever wants it may take it.
        const name = Gio.bus_own_name_on_connection(bus, UNITY,
            Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.DO_NOT_QUEUE, null, null);
        this.scope.add(() => Gio.bus_unown_name(name));
        options.watch(this.scope, ['progress-show-bar', 'progress-show-count'], this._changed);
    }

    onChanged(scope, fn) {
        this._listeners.add(fn);
        scope.add(() => this._listeners.delete(fn));
    }

    _followSource(source) {
        this.scope.connect(source, 'notify::count', this._changed);
        this._changed();
    }

    // What an app sends is only ever a number, a fraction and a yes or no; anything else is dropped.
    _onUpdate(sender, params) {
        const update = readUpdate(params.recursiveUnpack());
        if (!update)
            return;
        const {id, ...values} = update;
        if (!this._entries.has(id) && this._entries.size >= MAX_APPS)
            return;
        this._entries.set(id, {...this._entries.get(id), ...values, sender});
        if (!this._watches.has(sender)) {
            // The app is gone: so is its badge.
            this._watches.set(sender, Gio.bus_watch_name_on_connection(Gio.DBus.session, sender,
                Gio.BusNameWatcherFlags.NONE, null, () => this._forget(sender)));
        }
        this._changed();
    }

    _forget(sender) {
        const watch = this._watches.get(sender);
        if (watch)
            Gio.bus_unwatch_name(watch);
        this._watches.delete(sender);
        for (const [id, entry] of [...this._entries]) {
            if (entry.sender === sender)
                this._entries.delete(id);
        }
        if (this.scope.alive)
            this._changed();
    }

    _notifications(app) {
        const id = appIdOf(app.get_id());
        let n = 0;
        for (const source of Main.messageTray.getSources()) {
            const from = source.app ?? source._app;
            if (from === app || source._appId && ownerOf(source._appId) === id)
                n += source.count;
        }
        return n;
    }

    /** The app in front has no news. Returns whether that changed anything. */
    _look() {
        const app = this._apps.focusedApp;
        if (!app)
            return false;
        const id = app.get_id(), n = this._notifications(app);
        const changed = (this._seen.get(id) ?? 0) !== n;
        this._seen.set(id, n);
        return changed;
    }

    _unseen(app) {
        const id = app.get_id(), n = this._notifications(app);
        const seen = Math.min(this._seen.get(id) ?? 0, n);
        if (seen)
            this._seen.set(id, seen);
        else
            this._seen.delete(id);
        return n - seen;
    }

    /** Puts the badge and progress on a button. visible: false for an app's second button. */
    show(button, visible) {
        const entry = this._entries.get(appIdOf(button.app.get_id()));
        const count = visible && this.options.get('progress-show-count')
            ? entry?.count ?? this._unseen(button.app) : 0;
        const progress = visible && this.options.get('progress-show-bar') ? entry?.progress ?? null : null;

        if (count > 0) {
            if (!button._badge) {
                button._badge = new St.Label({
                    style_class: 'everbar-badge', x_expand: true, y_expand: true,
                    x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START,
                });
                button._container.add_child(button._badge);
            }
            button._badge.text = badgeText(count);
        } else if (button._badge) {
            button._badge.destroy();
            button._badge = null;
        }

        if (progress !== null) {
            if (!button._progress) {
                button._progress = new Progress();
                button._container.add_child(button._progress);
            }
            button._progress.set(progress);
            button._marks.makeWay(true);
        } else if (button._progress) {
            button._progress.destroy();
            button._progress = null;
            button._marks.makeWay(false);
        }
        const urgent = Boolean(entry?.urgent);
        if (urgent && !button._asked) {
            button.wiggle();
            button.view.hiding?.notified();
        }
        button._asked = urgent;
        button[urgent || button.urgent ? 'add_style_class_name' : 'remove_style_class_name']('urgent');
    }

    destroy() {
        this.scope.dispose();
        for (const sender of [...this._watches.keys()])
            this._forget(sender);
        this._listeners.clear();
    }
}
