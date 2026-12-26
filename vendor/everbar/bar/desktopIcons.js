// SPDX-License-Identifier: GPL-2.0-or-later
// Tells extensions that draw icons on the desktop (Desktop Icons NG and its kin) where a bar that hides comes out,
// so no icon ends up under it. A bar that stays needs none of this: GNOME keeps its edge free.
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {ExtensionState} from 'resource:///org/gnome/shell/misc/extensionUtils.js';

import {Scope} from '../shared/scope.js';

// The name those extensions gave to this agreement.
const AGREEMENT = '130cbc66-235c-4bd6-8571-98d2d8bba5e2';
const SIDE = {TOP: 'top', BOTTOM: 'bottom', LEFT: 'left', RIGHT: 'right'};

export class DesktopIcons {
    constructor(uuid) {
        this._uuid = uuid;
        this._margins = {};
        this.scope = new Scope();
        this.scope.connect(Main.extensionManager, 'extension-state-changed', (_m, extension) => this._tell(extension));
    }

    /** Called when a bar moves, or starts or stops hiding. */
    update(views) {
        const margins = {};
        for (const view of views.filter(v => v.hiding?.enabled && v.geometry)) {
            const {strip} = view.geometry;
            margins[view.screen.index] = {
                top: 0, bottom: 0, left: 0, right: 0, [SIDE[view.edge]]: view.vertical ? strip.width : strip.height,
            };
        }
        if (JSON.stringify(margins) === JSON.stringify(this._margins))
            return;
        this._margins = margins;
        this._tellAll();
    }

    _tellAll() {
        for (const uuid of Main.extensionManager.getUuids())
            this._tell(Main.extensionManager.lookup(uuid));
    }

    _tell(extension) {
        if (extension?.state !== ExtensionState.ACTIVE)
            return;
        const area = extension.stateObj?.DesktopIconsUsableArea;
        if (area?.uuid !== AGREEMENT)
            return;
        try {
            area.setMarginsForExtension(this._uuid, this._margins);
        } catch (e) {
            console.warn(`Everbar: ${extension.uuid} didn't take the bar's margins: ${e}`);
        }
    }

    destroy() {
        this.scope.dispose();
        this._margins = null;
        this._tellAll();
    }
}
