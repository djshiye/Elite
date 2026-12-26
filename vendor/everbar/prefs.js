// SPDX-License-Identifier: GPL-2.0-or-later
// Everbar's settings window. One file per page is in prefs/.
import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {appsPage} from './prefs/appsPage.js';
import {barPage} from './prefs/barPage.js';
import {clicksPage} from './prefs/clicksPage.js';
import {Context} from './prefs/context.js';
import {desktopPage} from './prefs/desktopPage.js';
import {lookPage} from './prefs/lookPage.js';
import {morePage} from './prefs/morePage.js';
import {previewsPage} from './prefs/previewsPage.js';
import {readScreens} from './prefs/screens.js';

export default class EverbarPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const ctx = new Context(this, window);
        window.set_default_size(860, 720);
        window.search_enabled = true;
        for (const makePage of [barPage, appsPage, lookPage, clicksPage, previewsPage, desktopPage, morePage])
            window.add(makePage(ctx));

        readScreens().then(screens => {
            ctx.screens = screens;
            ctx.screensChanged();
        }).catch(e => console.error(`Everbar: ${e.message}\n${e.stack}`));
    }
}
