// SPDX-License-Identifier: GPL-2.0-or-later
// Desktop icons: the files of the Desktop folder on the wallpaper. A program of its own draws them (app/), so that
// nothing it does can stall the desktop. Here it is started, kept running, and its window made into the desktop.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';

// As app/main.js names its window.
const TITLE = 'Desktop Icons';
const BUSY_TITLE = 'Desktop Icons (busy)';
const QUICK = 10000;        // a run shorter than this many milliseconds counts as a crash
const TRIES = 5;
const DELAY = 500;

export class DesktopIcons {
    constructor(settings, host) {
        this._settings = settings;
        this._host = host;
    }

    enable() {
        this._scope = new Scope();
        this._window = null;
        this._deaths = 0;
        this._scope.connect(global.display,
            'window-created', (_d, window) => this._created(window),
            'workareas-changed', () => this._place());
        this._scope.connect(Main.layoutManager, 'monitors-changed', () => this._place());
        this._start();
    }

    disable() {
        this._scope.dispose();
        this._scope = null;
        this._cancellable?.cancel();
        this._cancellable = null;
        const process = this._process;
        const isBusy = this._window?.title === BUSY_TITLE;
        this._process = this._client = this._window = null;
        if (!process)
            return;
        try {
            // The end of its input tells the program to finish.
            this._input.close(null);
        } catch {
            // it is gone already
        }
        // Unless it is copying or moving, there is nothing to wait for.
        if (!isBusy)
            process.force_exit();
        this._input = null;
    }

    _start() {
        const folder = GLib.path_get_dirname(GLib.filename_from_uri(import.meta.url)[0]);
        const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.STDIN_PIPE});
        const argv = ['gjs', '-m', `${folder}/app/main.js`, this._host.uuid];
        const started = GLib.get_monotonic_time();
        this._cancellable = new Gio.Cancellable();
        try {
            this._client = Meta.WaylandClient.new_subprocess(global.context, launcher, argv);
            this._process = this._client.get_subprocess();
            // The launcher holds the program's end of its connection. Kept, the window of a program that is gone
            // would stay until the launcher happens to be cleaned up.
            launcher.close();
        } catch (e) {
            console.error(`Everbar: the desktop icons could not be started: ${e.message}`);
            this._ended(0);
            return;
        }
        this._input = this._process.get_stdin_pipe();
        this._sent = '';
        this._send();
        const cancellable = this._cancellable;
        this._process.wait_async(cancellable, (process, result) => {
            try {
                process.wait_finish(result);
            } catch {
                return;         // cancelled by disable()
            }
            if (this._process === process)
                this._ended((GLib.get_monotonic_time() - started) / 1000);
        });
    }

    // It should not have ended. Again, a little later each time, unless it can't stay up at all.
    _ended(lasted) {
        this._process = this._client = this._window = this._input = null;
        this._deaths = lasted < QUICK ? this._deaths + 1 : 1;
        if (this._deaths >= TRIES) {
            console.error(`Everbar: the desktop icons ended ${TRIES} times in a row, so they stay off`);
            return;
        }
        this._scope.timeout(DELAY * 2 ** (this._deaths - 1), () => this._start());
    }

    get _area() {
        return Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
    }

    // The program lays its icons out for this size.
    _send() {
        const {width, height} = this._area ?? {};
        const line = `area ${width} ${height}\n`;
        if (!width || !this._input || line === this._sent)
            return;
        this._sent = line;
        try {
            this._input.write_all(new TextEncoder().encode(line), null);
        } catch {
            // it just ended; wait_async says so
        }
    }

    _isOurs(window) {
        try {
            return !!this._client?.owns_window(window);
        } catch {
            return false;
        }
    }

    _created(window) {
        // Only the desktop itself: not the menus and popovers, which are windows too.
        if (!this._isOurs(window) || window.get_window_type() !== Meta.WindowType.NORMAL || window.get_transient_for())
            return;
        // Its title can come after it is made, but before it is shown.
        if (!this._adopt(window)) {
            this._scope.connect(window, 'notify::title', () => this._adopt(window),
                'unmanaged', () => this._scope?.release(window));
        }
    }

    _adopt(window) {
        if (![TITLE, BUSY_TITLE].includes(window.title))
            return false;
        this._scope.release(window);
        this._window = window;
        window.set_type(Meta.WindowType.DESKTOP);
        window.hide_from_window_list();
        window.stick();
        this._scope.connect(window,
            'position-changed', () => this._place(),
            'size-changed', () => this._place(),
            'shown', () => this._shown(window),
            'unmanaged', () => {
                this._scope?.release(window);
                if (this._window === window)
                    this._window = null;
            });
        // Its size waits until it is shown: it has not answered GNOME about one yet.
        return true;
    }

    _shown(window) {
        this._place();
        window.lower();
        // A new window gets the keyboard. The one a person was working in keeps it.
        if (global.display.focus_window === window) {
            const workspace = global.workspace_manager.get_active_workspace();
            global.display.get_tab_list(Meta.TabList.NORMAL, workspace)
                .find(w => w !== window && !w.minimized)?.focus(global.get_current_time());
        }
    }

    _place() {
        this._send();
        const window = this._window;
        const area = this._area;
        if (!window || !area)
            return;
        // Window tweaks that act on every new window don't apply to the desktop.
        if (window.is_maximized())
            window.unmaximize();
        const now = window.get_frame_rect();
        if (now.x !== area.x || now.y !== area.y || now.width !== area.width || now.height !== area.height)
            window.move_resize_frame(false, area.x, area.y, area.width, area.height);
    }
}
