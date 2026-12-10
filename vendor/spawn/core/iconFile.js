// IconFileCheck: is a user-chosen icon file (outside Spawn's own icon folder) a regular, decodable image? Checked
// in the background with a deadline, so an icon on a hung network share can never freeze the shell.
//
// Public API:
//   new IconFileCheck(scope, options?: {timeoutMs?, query?: QueryFn, sniff?: SniffFn})
//   check.check(path): Promise<IconVerdict>     'ok' | 'bad' (missing, not a regular file, not an image) | 'timeout'
//   check.last(path): IconVerdict | undefined   the verdict of the latest finished check of `path` (this session)
//   Disposing the scope cancels everything; later checks answer 'timeout'.
//
// Concurrent checks of one path share one check, and a path whose sniff overran stays "timeout" until the sniff
// calls back, so a share that answers stat but hangs on reads parks at most one worker thread per file.
//
// One instance is SHARED by every panel button: its FileProbe remembers a hung mount, so after one overrun further
// checks below that mount answer 'timeout' at once instead of parking another worker thread in it.
import Gio from 'gi://Gio';
import GdkPixbuf from 'gi://GdkPixbuf';
import { FileProbe } from './fileProbe.js';
const DEFAULT_TIMEOUT_MS = 2000; // only decides when the button gives up and shows the fallback; nothing blocks
const defaultSniff = (path, cancellable, done) => {
    GdkPixbuf.Pixbuf.get_file_info_async(path, cancellable, (_source, res) => {
        try {
            done(GdkPixbuf.Pixbuf.get_file_info_finish(res)[0] !== null);
        }
        catch {
            done(false); // "Failed to recognize image format", an I/O error, cancelled
        }
    });
};
export class IconFileCheck {
    _scope;
    _probe;
    _sniff;
    _timeoutMs;
    _cancellable = new Gio.Cancellable();
    _last = new Map();
    _pending = new Set();
    _inFlight = new Map();
    _sniffing = new Set(); // sniffs started and not yet called back
    _disposed = false;
    constructor(scope, options = {}) {
        this._scope = scope;
        this._timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
        this._sniff = options.sniff ?? defaultSniff;
        this._probe = new FileProbe(scope.child('icon probe'), { timeoutMs: this._timeoutMs, query: options.query });
        scope.add(() => {
            this._disposed = true;
            this._cancellable.cancel();
            for (const resolve of [...this._pending])
                resolve('timeout');
        }, 'IconFileCheck');
    }
    last(path) {
        return this._last.get(path);
    }
    async check(path) {
        if (this._disposed)
            return 'timeout';
        let running = this._inFlight.get(path);
        if (!running) {
            running = this._verdict(path).catch(() => 'bad');
            this._inFlight.set(path, running);
            void running.finally(() => this._inFlight.delete(path));
        }
        const verdict = await running;
        if (!this._disposed)
            this._last.set(path, verdict);
        return verdict;
    }
    async _verdict(path) {
        // FileQueryInfoFlags.NONE follows symlinks, like GLib.file_test(IS_REGULAR).
        const r = await this._probe.query(Gio.File.new_for_path(path), 'standard::type');
        if (r.state === 'timeout')
            return 'timeout';
        if (r.state === 'missing' || r.info?.get_file_type() !== Gio.FileType.REGULAR)
            return 'bad';
        if (this._disposed)
            return 'timeout';
        if (this._sniffing.has(path))
            return 'timeout'; // an earlier sniff of this file is still stuck in the mount
        return this._sniffWithDeadline(path);
    }
    _sniffWithDeadline(path) {
        return new Promise(resolve => {
            let cancelTimer = () => { };
            const finish = (v) => {
                if (!this._pending.delete(finish))
                    return; // a late answer after the first one
                cancelTimer();
                resolve(v);
            };
            this._pending.add(finish);
            this._sniffing.add(path);
            cancelTimer = this._scope.timeout(this._timeoutMs, () => finish('timeout'));
            try {
                this._sniff(path, this._cancellable, isImage => {
                    this._sniffing.delete(path);
                    finish(isImage ? 'ok' : 'bad');
                });
            }
            catch {
                this._sniffing.delete(path);
                finish('bad');
            }
        });
    }
}
