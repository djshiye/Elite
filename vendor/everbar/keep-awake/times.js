// SPDX-License-Identifier: GPL-2.0-or-later
// For how long. Free of GNOME imports, so the tests run it on its own.

export const OFF = 0;
export const FOREVER = Infinity;

/** The choices in the menu, in minutes. */
export const CHOICES = [[FOREVER, 'Until I turn it off'], [30, '30 minutes'], [60, '1 hour'], [120, '2 hours'], [240, '4 hours']];

/** When it ends, as a time in milliseconds. */
export const endOf = (minutes, now) => minutes === FOREVER ? FOREVER : now + minutes * 60000;

/** Whether it still goes on at `now`. */
export const isOn = (end, now) => end > now;

/** How long to wait before looking again. The clock may be changed and the computer may sleep, so never very long. */
export const nextLook = (end, now) => Math.min(60000, Math.max(0, end - now));

export const SUSPEND = 4, IDLE = 8;    // GNOME’s session manager’s numbers

/** What GNOME is asked not to do. */
export function flagsFor({isWanted, keepsScreen}) {
    if (!isWanted)
        return 0;
    return SUSPEND | (keepsScreen ? IDLE : 0);
}
