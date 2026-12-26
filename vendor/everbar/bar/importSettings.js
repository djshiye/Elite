// SPDX-License-Identifier: GPL-2.0-or-later
// Brings over what a person set in Dash to Panel. Everbar's settings have the same names and values, so they
// go over one to one. Only what the person changed: everything else gets Everbar's own look.
import {copyChanged, oldSettings} from '../shared/oldSettings.js';
import {mergeMenuEntries} from './menuEntries.js';

export function importSettings(settings) {
    const old = oldSettings('dash-to-panel');
    copyChanged(old, settings);
    // There, names came with every window having its own button, unless their width was 0.
    if (old.get_user_value('group-apps')?.unpack() === false && settings.get_user_value('show-window-titles') === null &&
        old.get_user_value('group-apps-label-max-width')?.unpack() !== 0)
        settings.set_boolean('show-window-titles', true);
    // There, the previews' background had an opacity of its own from the start. Here that is a switch, off at first.
    if (old.get_user_value('preview-custom-opacity') !== null && old.get_user_value('preview-use-custom-opacity') === null &&
        settings.get_user_value('preview-use-custom-opacity') === null)
        settings.set_boolean('preview-use-custom-opacity', true);
    const entries = mergeMenuEntries(settings.get_string('context-menu-entries'),
        old.get_strv('panel-context-menu-titles'), old.get_strv('panel-context-menu-commands'));
    if (entries)
        settings.set_string('context-menu-entries', entries);
}
