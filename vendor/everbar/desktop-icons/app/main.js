// SPDX-License-Identifier: GPL-2.0-or-later
// The program that draws the desktop icons. GNOME Shell starts it (../index.js) and tells it the size of the screen's
// work area on standard input. It ends when that input does: when the part is turned off, or the shell goes away.
//
//   gjs -m main.js <uuid of the extension>
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GioUnix from 'gi://GioUnix';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';
import {programArgs} from 'system';

import {Actions} from './actions.js';
import {Canvas} from './canvas.js';
import {clearLeftovers} from './files.js';
import {connectInput} from './input.js';
import {DesktopModel} from './model.js';

// The shell knows the window by its title, and by the second one that work on files is under way.
const TITLE = 'Desktop Icons';
const BUSY_TITLE = 'Desktop Icons (busy)';
const SCHEMA = 'org.gnome.shell.extensions.everbar.desktop-icons';

const [uuid] = programArgs;
// The shell may have set this for us alone; apps opened from the desktop choose for themselves.
GLib.unsetenv('GDK_BACKEND');

function readSettings() {
    const here = Gio.File.new_for_uri(import.meta.url).get_parent();
    const folder = here.get_parent().get_parent().get_child('schemas');
    const source = Gio.SettingsSchemaSource.new_from_directory(folder.get_path(), Gio.SettingsSchemaSource.get_default(), false);
    return new Gio.Settings({settings_schema: source.lookup(SCHEMA, true)});
}

const app = new Adw.Application({application_id: 'io.github.djshiye.DesktopIcons', flags: Gio.ApplicationFlags.NON_UNIQUE});

function build() {
    const provider = new Gtk.CssProvider();
    provider.load_from_file(Gio.File.new_for_uri(import.meta.url).get_parent().get_child('style.css'));
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);

    const settings = readSettings();
    const window = new Adw.ApplicationWindow({application: app, title: TITLE, css_classes: ['desktop-icons']});
    let working = 0, isLeaving = false;
    const busy = promise => {
        working++;
        window.title = BUSY_TITLE;
        promise.finally(() => {
            if (--working)
                return;
            window.title = TITLE;
            if (isLeaving)
                app.quit();
        });
    };

    let canvas = null, actions = null;
    const toasts = new Adw.ToastOverlay();
    const model = new DesktopModel(settings, () => {
        canvas.update();
        actions.updated();
    }, text => actions.fail(text));
    canvas = new Canvas(settings, model);
    actions = new Actions(canvas, settings, model, window, toasts, uuid, busy);
    toasts.child = canvas.scroller;
    window.content = toasts;
    connectInput(canvas, actions, settings, model, window);
    // Only the shell takes the desktop away.
    window.connect('close-request', () => true);

    settings.connect('changed', (_s, key) => {
        if (key === 'show-home' || key === 'show-trash')
            model.rescan();
        else if (key === 'icon-size')
            canvas.reset();
        else
            canvas.update();
    });
    Gtk.Settings.get_default().connect('notify::gtk-xft-dpi', () => canvas.reset());

    const input = new Gio.DataInputStream({base_stream: GioUnix.InputStream.new(0, false)});
    const listen = () => input.read_line_async(GLib.PRIORITY_DEFAULT, null, (_s, result) => {
        let line = null;
        try {
            [line] = input.read_line_finish_utf8(result);
        } catch {
            // the same as the end of it
        }
        if (line === null) {
            isLeaving = true;
            window.visible = false;
            if (!working)
                app.quit();
            return;
        }
        const match = /^area (\d+) (\d+)$/.exec(line);
        if (match) {
            const isFirst = !canvas.area;
            canvas.area = {width: Number(match[1]), height: Number(match[2])};
            if (isFirst) {
                window.set_default_size(canvas.area.width, canvas.area.height);
                window.present();
                canvas.reset();
                model.start();
                clearLeftovers().catch(e => console.warn(`Desktop icons: ${e.message}`));
            } else {
                canvas.update();
            }
        }
        listen();
    });
    listen();
    app.hold();
}

app.connect('startup', build);
app.connect('activate', () => {});
app.run([]);
