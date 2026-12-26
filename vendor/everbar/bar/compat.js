// SPDX-License-Identifier: GPL-2.0-or-later
// How other extensions find the bars. Extensions written for Dash to Panel look at `global.dashToPanel`; the bars
// are published there in the shape they expect, so Everglass and Spawn work without knowing Everbar:
//
//   global.dashToPanel.panels[i]  a live actor (the taskbar) with .panel .panelBox .monitor .isPrimary .statusArea
//                                 .taskbar (._box, ._getAppIcons()) .intellihide (.enabled, revealAndHold(), release())
//   'panels-created'              emitted when the list changed
//
// The same object is global.everbar. It is never put over Dash to Panel's own.
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';

export class Published {
    constructor() {
        this.emitter = new EventEmitter();
        this.emitter.panels = [];
        global.everbar = this.emitter;
        if (!global.dashToPanel)
            global.dashToPanel = this.emitter;
    }

    set(views) {
        this.emitter.panels = views.map(v => v.taskbar);
        this.emitter.emit('panels-created');
    }

    destroy() {
        this.emitter.panels = [];
        if (global.dashToPanel === this.emitter)
            delete global.dashToPanel;
        delete global.everbar;
    }
}
