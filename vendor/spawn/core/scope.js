// Scope: LIFO disposer that owns every resource an object creates.
//
// Public API:
//   new Scope(label?)
//   scope.add(fn, label?)            register a teardown; returns `release()` which runs
//                                    that teardown NOW (once) and unregisters it
//   scope.connect(obj, sig, cb)      obj.connect + automatic disconnect; returns the
//                                    handler id
//   scope.timeout(ms, cb)            one-shot GLib timeout, owned; returns cancel()
//   scope.interval(ms, cb)           repeating GLib timeout (cb returns false to stop)
//   scope.idle(cb)                   one-shot idle; returns cancel()
//   scope.child(label?)              nested Scope disposed with its parent; disposing the child
//                                    releases its entry in the parent (no dead entries pile up),
//                                    and a child that is reused after dispose re-registers itself
//   scope.dispose()                  runs teardowns newest-first, each in try/catch;
//                                    never throws; the scope is re-usable afterwards
//   scope.size                       number of live teardowns (for tests)
//
// Callbacks passed to timeout/interval/idle/connect are wrapped in try/catch so a
// throwing callback cannot escape into the shell main loop.
import GLib from 'gi://GLib';
import { error } from './log.js';
export class Scope {
    /** The newest live teardown; the live ones form a linked list towards the oldest. */
    _last = null;
    _count = 0;
    _label;
    /** For a child scope: the parent and the parent's entry that disposes this scope. */
    _parent = null;
    _parentEntry = null;
    _disposing = false;
    constructor(label = 'scope') {
        this._label = label;
    }
    get label() {
        return this._label;
    }
    get size() {
        return this._count;
    }
    add(fn, label = 'teardown') {
        const entry = this._register(fn, label);
        return () => {
            if (this._forget(entry))
                this._run(entry);
        };
    }
    connect(obj, signal, callback) {
        const id = obj.connect(signal, (...args) => {
            try {
                return callback(...args);
            }
            catch (e) {
                error(`handler for '${signal}' threw in ${this._label}`, e);
                return undefined;
            }
        });
        this._register(() => obj.disconnect(id), `disconnect ${signal}`);
        return id;
    }
    timeout(ms, callback) {
        return this._source('timeout', done => GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(0, ms), () => {
            done();
            this._call(callback);
            return GLib.SOURCE_REMOVE;
        }));
    }
    interval(ms, callback) {
        return this._source('interval', done => GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(1, ms), () => {
            if (this._call(callback) !== false)
                return GLib.SOURCE_CONTINUE;
            done();
            return GLib.SOURCE_REMOVE;
        }));
    }
    idle(callback) {
        return this._source('idle', done => GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            done();
            this._call(callback);
            return GLib.SOURCE_REMOVE;
        }));
    }
    child(label = 'child') {
        const c = new Scope(`${this._label}/${label}`);
        c._parent = this;
        c._attach(`child ${label}`);
        return c;
    }
    dispose() {
        this._disposing = true;
        try {
            // Drop our entry from the parent so disposed children do not pile up there. When the
            // parent is the one disposing us, it already popped the entry and this is a no-op.
            this._detach();
            // Teardowns may register new teardowns while running; loop until empty.
            for (let entry = this._pop(); entry; entry = this._pop())
                this._run(entry);
        }
        finally {
            this._disposing = false;
        }
    }
    _attach(label = 'child') {
        this._parentEntry = this._parent?._register(() => this.dispose(), label) ?? null;
    }
    _detach() {
        const entry = this._parentEntry;
        this._parentEntry = null;
        if (entry)
            this._parent?._forget(entry);
    }
    _register(fn, label) {
        // A disposed child that is used again must be disposed with its parent again.
        if (this._parent && !this._parentEntry && !this._disposing)
            this._attach();
        const entry = { fn, label, prev: this._last, next: null, live: true };
        if (this._last)
            this._last.next = entry;
        this._last = entry;
        this._count++;
        return entry;
    }
    _forget(entry) {
        if (!entry.live)
            return false;
        entry.live = false;
        if (entry.prev)
            entry.prev.next = entry.next;
        if (entry.next)
            entry.next.prev = entry.prev;
        else
            this._last = entry.prev;
        entry.prev = entry.next = null;
        this._count--;
        return true;
    }
    /** Remove and return the newest live teardown. */
    _pop() {
        const entry = this._last;
        if (entry)
            this._forget(entry);
        return entry;
    }
    _run(entry) {
        try {
            entry.fn();
        }
        catch (e) {
            error(`teardown '${entry.label}' failed in ${this._label}`, e);
        }
    }
    _call(callback) {
        try {
            return callback();
        }
        catch (e) {
            error(`callback threw in ${this._label}`, e);
            return false;
        }
    }
    // Registers a GLib source. `create` receives a `done` function that the source calls
    // when it finishes by itself, so the teardown never removes a source that is gone.
    _source(label, create) {
        let id = 0;
        let finished = false;
        let entry = null;
        const done = () => {
            finished = true;
            if (entry)
                this._forget(entry);
        };
        id = create(done);
        entry = this._register(() => {
            if (!finished) {
                finished = true;
                GLib.Source.remove(id);
            }
        }, label);
        const registered = entry;
        return () => {
            if (this._forget(registered))
                this._run(registered);
        };
    }
}
