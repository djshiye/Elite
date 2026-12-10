// Settings window: a banner when Spawn itself is switched off ("Turn On") or failed to start (its error text and a
// Report an Issue button). Without it, changes seem to do nothing. Asks GNOME Shell's extension service
// (org.gnome.Shell.Extensions GetExtensionInfo) once when the window opens, then follows ExtensionStateChanged.
//
// Public API:
//   showStatusBanner(ctx, uuid, issuesUrl): void   fire and forget; never throws
//   applyStatus(window, previous, status, uuid, issuesUrl): Adw.Banner | null   one state's banner (also for the dev tools)
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import { statusOf } from '../core/extensionState.js';
import { onWindowClose } from './widgets.js';
import { showBanner } from './updateToast.js';
const NAME = 'org.gnome.Shell.Extensions';
const PATH = '/org/gnome/Shell/Extensions';
function unpackInfo(variant) {
    const info = variant?.deepUnpack()?.[0];
    if (!info || info['state'] === undefined)
        return null;
    return {
        state: Number(info['state'].deepUnpack()),
        error: info['error'] ? String(info['error'].deepUnpack()) : '',
    };
}
/** Shows (or clears) the banner for `status`; returns it. Exported so the dev tools can show each state. */
export function applyStatus(window, previous, status, uuid, issuesUrl) {
    if (previous) {
        // take the old banner out, so a state that flips back and forth does not pile up hidden banners
        previous.revealed = false;
        let w = previous.get_parent();
        while (w && !('add_top_bar' in w))
            w = w.get_parent();
        w?.remove(previous);
    }
    if (status.kind === 'off') {
        return showBanner(window, 'Spawn is turned off. Changes apply when it is on.', {
            label: 'Turn On',
            onClick: () => call('EnableExtension', uuid),
        });
    }
    if (status.kind === 'error') {
        const detail = status.message !== '' ? `: ${status.message}` : '';
        return showBanner(window, `Spawn could not start${detail}`, {
            label: 'Report an Issue',
            onClick: () => {
                try {
                    Gio.AppInfo.launch_default_for_uri(issuesUrl, null);
                }
                catch {
                    // no browser: nothing to do
                }
            },
        });
    }
    return null;
}
function call(method, arg) {
    try {
        Gio.DBus.session.call(NAME, PATH, NAME, method, new GLib.Variant('(s)', [arg]), null, Gio.DBusCallFlags.NONE, 2000, null, null);
    }
    catch {
        // no session bus
    }
}
export function showStatusBanner(ctx, uuid, issuesUrl) {
    const window = ctx.window;
    let banner = null;
    const show = (state, error) => {
        banner = applyStatus(window, banner, statusOf(state, error), uuid, issuesUrl);
    };
    try {
        Gio.DBus.session.call(NAME, PATH, NAME, 'GetExtensionInfo', new GLib.Variant('(s)', [uuid]), new GLib.VariantType('(a{sv})'), Gio.DBusCallFlags.NONE, 2000, null, (connection, result) => {
            try {
                const info = unpackInfo(connection?.call_finish(result));
                if (info)
                    show(info.state, info.error);
            }
            catch {
                // the extension service is not there (a plain gjs run): nothing to say
            }
        });
        const id = Gio.DBus.session.signal_subscribe(NAME, NAME, 'ExtensionStateChanged', PATH, null, Gio.DBusSignalFlags.NONE, (_c, _s, _p, _i, _n, params) => {
            const [changed, info] = params.deepUnpack();
            if (changed !== uuid || info['state'] === undefined)
                return;
            show(Number(info['state'].deepUnpack()), info['error'] ? String(info['error'].deepUnpack()) : '');
        });
        onWindowClose(ctx, () => Gio.DBus.session.signal_unsubscribe(id));
    }
    catch {
        // no session bus: nothing to say
    }
}
