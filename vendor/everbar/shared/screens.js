// SPDX-License-Identifier: GPL-2.0-or-later
// The screens, with the names the settings use for them.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {primaryScreen, screenList} from './model.js';

/** [{id, index, primary, connector, vendor, serial}] in the order of Main.layoutManager.monitors. */
export function readScreens() {
    const {monitors, primaryIndex} = Main.layoutManager;
    const found = monitors.map((_m, index) => ({primary: index === primaryIndex}));
    try {
        const logical = global.backend.get_monitor_manager().get_logical_monitors();
        for (const lm of logical) {
            const screen = found[lm.get_number()];
            const monitor = lm.get_monitors()[0];
            if (!screen || !monitor)
                continue;
            screen.vendor = monitor.get_vendor() ?? '';
            screen.serial = monitor.get_serial() ?? '';
            screen.connector = monitor.get_connector() ?? '';
        }
    } catch (e) {
        console.warn(`Everbar: the screens' names could not be read, so they go by number: ${e}`);
    }
    return screenList(found);
}

export {primaryScreen};
