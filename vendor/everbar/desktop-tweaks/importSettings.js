// SPDX-License-Identifier: GPL-2.0-or-later
// Brings over what a person set in Just Perfection. The settings have the same names and values.
import {copyChanged, oldSettings} from '../shared/oldSettings.js';

export function importSettings(settings) {
    copyChanged(oldSettings('just-perfection'), settings);
}
