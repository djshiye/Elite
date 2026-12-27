// SPDX-License-Identifier: GPL-2.0-or-later
// The desktop instead of the overview after login.
//
// Ubuntu's GNOME has a setting of its own for this, which it reads before any extension runs. Left at "overview",
// the overview would open and close again at every login. So that setting is changed while a person wants the
// desktop. GNOME itself has no such setting: there, each login is steered to the desktop as it happens.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const START_KEY = 'start-in-overview';
let firstTime = true;     // since GNOME Shell started

const hasSetting = () => global.settings.settings_schema.has_key(START_KEY);

/**
 * Starts on the desktop from now on. `settings` remembers in its key `changedKey` that it was us who changed
 * the system's setting: someone who had already chosen the desktop keeps that choice when Everbar goes.
 */
export function startOnDesktop(scope, settings, changedKey) {
    if (hasSetting()) {
        if (!global.settings.get_boolean(START_KEY))
            return;
        settings.set_boolean(changedKey, true);
        global.settings.set_boolean(START_KEY, false);
    }
    // This login: GNOME opens the overview, or has already done so.
    if (firstTime)
        leaveOverview(scope);
    firstTime = false;
}

/** The system's own way of starting comes back, if it was us who changed it. */
export function giveBackStart(settings, changedKey) {
    if (!settings.get_boolean(changedKey))
        return;
    settings.reset(changedKey);
    if (hasSetting())
        global.settings.reset(START_KEY);
}

// GNOME waits for its overview to be drawn before the login is over, with everything under a cover until then.
// Closing it earlier would leave the cover there for good.
function leaveOverview(scope) {
    const {overview, layoutManager, sessionMode} = Main;
    const hide = () => overview.visible && overview.hide();
    if (!layoutManager._startingUp) {
        hide();
        return;
    }
    let done = () => {};
    if (!overview.visible) {
        // As in a session without an overview, GNOME fades the desktop in. Ubuntu's has made up its mind by now,
        // so its overview gets nothing to do.
        const {hasOverview} = sessionMode;
        sessionMode.hasOverview = false;
        overview.runStartupAnimation = async () => {};
        done = () => {
            sessionMode.hasOverview = hasOverview;
            delete overview.runStartupAnimation;
            done = () => {};
        };
    }
    scope.add(() => done()).connect(layoutManager, 'startup-complete', () => {
        done();
        hide();
    });
}
