// Alt+Tab without window previews: the switcher stays a row of app icons. Picking
// an app brings it forward as a whole, and the list of an app's windows (the
// thumbnails that open after a short pause, or with the arrow keys) never opens.
// Alt+` (switch between the windows of one app), opened on its own or pressed while
// Alt+Tab is open, works as in GNOME: it shows that app's windows to pick from,
// because that is the only way to see which window comes next. Up to 1.7.12 it did
// nothing (the window it picked was thrown away, so the focused one stayed).
//
// Same as the separate "Alt-Tab: No Window Previews" extension
// (alttab-no-previews@local), which this replaces: on Apply the app switches that
// one off, and Restore switches it back on.
//
// GNOME's AppSwitcherPopup is made anew on each Alt+Tab, so its prototype is the
// only place to change it. Another extension may change the same methods after us
// and put ours back when it stops, after we stopped. So our versions stay harmless
// when left behind: switched off, they only call the method they replaced.

import Meta from 'gi://Meta';

import * as AltTab from 'resource:///org/gnome/shell/ui/altTab.js';

let ours = null;    // {select, timeout, initial, keys, was: {...}} while ours are in place
let on = false;     // whether a left-behind copy of ours still hides the previews

// Alt+` and Shift+Alt+` (or whatever keys the user gave "switch windows of an app").
function windowsAsked(action) {
    const a = Meta.KeyBindingAction;
    return a !== undefined && action !== undefined &&
        (action === a.SWITCH_GROUP || action === a.SWITCH_GROUP_BACKWARD);
}

function install() {
    const proto = AltTab.AppSwitcherPopup?.prototype;
    if (ours || typeof proto?._select !== 'function' || typeof proto._timeoutPopupThumbnails !== 'function')
        return false;
    const was = {select: proto._select, timeout: proto._timeoutPopupThumbnails,
        initial: proto._initialSelection, keys: proto._keyPressHandler};
    const select = function (app, window, forceAppFocus) {
        // The app, never one of its windows: unless Alt+` asked for this app's windows
        // in this popup (see windowsAsked), then GNOME's own choice.
        if (!on || (window != null && this._fgWindows))
            return was.select.call(this, app, window, forceAppFocus);
        return was.select.call(this, app, null, true);
    };
    const timeout = function (...args) {
        if (!on)
            return was.timeout.apply(this, args);
        // The pause timer never builds the preview list.
        this._thumbnailTimeoutId = 0;
        this._thumbnailsFocused = false;
        return undefined;
    };
    // Alt+` opened the switcher (GNOME uses the same popup for it), or was pressed in it.
    const initial = typeof was.initial === 'function' ? function (backward, binding, ...rest) {
        if (on && typeof binding === 'string' && binding.startsWith('switch-group'))
            this._fgWindows = true;
        return was.initial.call(this, backward, binding, ...rest);
    } : null;
    const keys = typeof was.keys === 'function' ? function (keysym, action, ...rest) {
        if (on && windowsAsked(action))
            this._fgWindows = true;
        return was.keys.call(this, keysym, action, ...rest);
    } : null;
    proto._select = select;
    proto._timeoutPopupThumbnails = timeout;
    if (initial)
        proto._initialSelection = initial;
    if (keys)
        proto._keyPressHandler = keys;
    ours = {select, timeout, initial, keys, was};
    return true;
}

function uninstall() {
    on = false;
    if (!ours)
        return;
    const proto = AltTab.AppSwitcherPopup.prototype;
    // Only where ours are still on top: over another extension's, theirs stay, and
    // ours under them now only pass the call on.
    if (proto._select === ours.select)
        proto._select = ours.was.select;
    if (proto._timeoutPopupThumbnails === ours.timeout)
        proto._timeoutPopupThumbnails = ours.was.timeout;
    if (ours.initial && proto._initialSelection === ours.initial)
        proto._initialSelection = ours.was.initial;
    if (ours.keys && proto._keyPressHandler === ours.keys)
        proto._keyPressHandler = ours.was.keys;
    ours = null;
}

export class AltTabApps {
    constructor(cfg) {
        this.update(cfg);
    }

    update(cfg) {
        if (cfg.desktop?.altTabApps) {
            if (ours || install())
                on = true;
            else
                console.warn('Fedora Glass: this GNOME\'s Alt+Tab is not the one we know; it keeps its window previews');
        } else {
            uninstall();
        }
    }

    destroy() {
        uninstall();
    }
}

/**
 * Whether the app switcher shows no window previews right now: it then shows only
 * app icons until Alt+` asks for an app's windows (windows.js keeps the glass of
 * hidden windows only for switchers that show them).
 */
export function appSwitcherHidesPreviews() {
    return on && Boolean(ours);
}

// For the tests.
export function _state() {
    return {installed: Boolean(ours), on};
}
