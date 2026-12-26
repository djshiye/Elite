// SPDX-License-Identifier: GPL-2.0-or-later
// A file (or a text, a tab…) dragged from an app over the bar: resting on an app brings its window forward, so it
// can be dropped there. With several windows their pictures come up to choose from; the empty bar opens the overview.
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';

const REST_MS = 350, OVERVIEW_MS = 700, LEAVE_MS = 400;

export class FileDrag {
    constructor(bar) {
        this.bar = bar;
        this.scope = new Scope();
        this.active = false;
        this._on = null;            // what the pointer rests on
        this._monitor = {dragMotion: event => this._motion(event)};
        this.scope.connect(Main.xdndHandler, 'drag-begin', () => this._begin(), 'drag-end', () => this._end());
        this.scope.add(() => this._end());
    }

    _begin() {
        if (this.active)
            return;
        this.active = true;
        DND.addDragMonitor(this._monitor);
    }

    _end() {
        if (!this.active)
            return;
        this.active = false;
        this._rest(null);
        this._leave = this.scope.cancel(this._leave);
        DND.removeDragMonitor(this._monitor);
        if (this._opened)
            this.bar.previews.close();
        this._opened = false;
    }

    _motion({source, x, y, targetActor}) {
        if (source === Main.xdndHandler)
            this._rest(this._find(targetActor, x, y));
        return DND.DragMotionResult.CONTINUE;
    }

    _find(actor, x, y) {
        const {views, previews} = this.bar;
        const within = list => list.find(a => a === actor || a.contains(actor));
        if (!actor)
            return null;
        if (previews.popup === actor || previews.popup.contains(actor))
            return within(previews.popup.list.get_children()) ?? previews.popup;
        for (const view of views) {
            if (!view.panelBox.contains(actor))
                continue;
            return within(view.taskbar.buttons) ?? (view.showApps === actor || view.isEmptyAt(x, y) ? view : null);
        }
        return null;
    }

    _rest(on) {
        if (on === this._on)
            return;
        this._on = on;
        this._wait = this.scope.cancel(this._wait);
        this._leave = this.scope.cancel(this._leave);
        const {previews, views} = this.bar;
        if (this._opened && on !== previews.button && on !== previews.popup && !(on && previews.popup.contains(on))) {
            this._leave = this.scope.timeout(LEAVE_MS, () => {
                this._leave = 0;
                this._opened = false;
                previews.close();
            });
        }
        if (!on || on === previews.popup)
            return;
        this._wait = this.scope.timeout(views.includes(on) ? OVERVIEW_MS : REST_MS, () => {
            this._wait = 0;
            this._open(on);
        });
    }

    _open(on) {
        const {previews, views} = this.bar;
        if (views.includes(on)) {
            this.bar.overview.showOn(on);
            Main.overview.show();
        } else if (on.windows?.length > 1) {
            this._opened = true;
            previews.openFor(on);
        } else {
            const window = on.windows ? on.windows[0] : on.window;
            if (!window)
                return;
            this._opened = false;
            previews.close();
            Main.activateWindow(window);
        }
    }

    destroy() {
        this.scope.dispose();
    }
}
