// SPDX-License-Identifier: GPL-2.0-or-later
// The bar: one on every screen, or only on the main one. This file makes and unmakes them, and changes the few
// places in GNOME that expect its bar at the top.
import St from 'gi://St';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {HotCorner} from 'resource:///org/gnome/shell/ui/layout.js';
import {LookingGlass} from 'resource:///org/gnome/shell/ui/lookingGlass.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {Scope} from '../shared/scope.js';
import {Actions} from './actions.js';
import {Apps} from './apps.js';
import {Badges} from './badges.js';
import {Published} from './compat.js';
import {DesktopIcons} from './desktopIcons.js';
import {FileDrag} from './fileDrag.js';
import {Hotkeys} from './hotkeys.js';
import {forgetIconColors} from './iconColor.js';
import {Options} from './options.js';
import {Overview} from './overview.js';
import {BarPanel} from './panel.js';
import {Previews} from './previews.js';
import {primaryScreen, readScreens} from '../shared/screens.js';
import {WindowWatch} from './windows.js';

const SIDES = {TOP: St.Side.TOP, BOTTOM: St.Side.BOTTOM, LEFT: St.Side.LEFT, RIGHT: St.Side.RIGHT};

/** GNOME makes the clock's and system menu as high as the main screen allows. This one may be smaller. */
function fitMenu({actor}, view) {
    if (!/^max-height: \d+px;$/.test(actor.style ?? ''))
        return;
    const {height} = Main.layoutManager.getWorkAreaForMonitor(view.screen.index);
    const besideBar = view.monitor.height - (view.vertical ? 0 : view.panelBox.height);
    const room = Math.min(height, besideBar) - actor.margin_top - actor.margin_bottom;
    actor.style = `max-height: ${Math.floor(room / view.scale)}px;`;
}

// Changes that need other bars, not just other places for the same ones.
const REBUILD_KEYS = ['multi-monitors', 'primary-monitor', 'stockgs-keep-top-panel'];

export class Bar {
    constructor(settings, host) {
        this._settings = settings;
        this.host = host;
    }

    enable() {
        this.options = new Options(this._settings);
        this.scope = new Scope();
        this.views = [];
        this.openMenus = new Set();
        this._sides = new Map();
        this.apps = new Apps(this.options);
        this.badges = new Badges(this.options, this.apps);
        this.windows = new WindowWatch();
        this.actions = new Actions(this);
        this.previews = new Previews(this);
        this.overview = new Overview(this);
        this.fileDrag = new FileDrag(this);
        this.desktopIcons = new DesktopIcons(this.host.uuid);
        this._published = new Published();
        this._inject = new InjectionManager();
        this._changeGnome();
        this.scope.connect(Main.layoutManager, 'hot-corners-changed', () => this.overview.moveHotCorners());
        this._build();
        this.hotkeys = new Hotkeys(this);

        const rebuild = this.scope.beforeRedraw(() => this._rebuild());
        this.scope.connect(Main.layoutManager, 'monitors-changed', rebuild);
        // Another session mode: GNOME filled its boxes again (its own handler runs before this one).
        this.scope.connect(Main.sessionMode, 'updated', () => this.views.find(v => v.main)?.panelUpdated());
        this.scope.connect(St.ThemeContext.get_for_stage(global.stage), 'notify::scale-factor', rebuild);
        this.scope.connect(St.TextureCache.get_default(), 'icon-theme-changed', forgetIconColors);
        this.options.watch(this.scope, REBUILD_KEYS, rebuild);
        this.options.watch(this.scope, ['stockgs-panelbtn-click-only'], () => this._setMenuSwitching());
        this.options.watch(this.scope, ['stockgs-force-hotcorner'], () => Main.layoutManager._updateHotCorners());
        this._setMenuSwitching();
    }

    disable() {
        this.hotkeys?.destroy();
        this.previews?.close(true);
        for (const menu of [...this.openMenus ?? []])
            menu.destroy();
        this._setMenuSwitching(false);
        this._inject?.clear();
        this._takeDown();
        this._published?.destroy();
        this.fileDrag?.destroy();
        this.desktopIcons?.destroy();
        this.previews?.destroy();
        this.overview?.destroy();
        this.badges?.destroy();
        this.apps?.destroy();
        this.windows?.destroy();
        this.scope?.dispose();
        for (const [menu, side] of this._sides ?? []) {
            if (menu._boxPointer?.get_stage())
                menu._boxPointer.updateArrowSide(side);
        }
        this._sides = null;
        // Minimised windows no longer fly to a bar that is gone.
        for (const actor of global.get_window_actors())
            actor.meta_window.set_icon_geometry(null);
        this.options?.destroy();
        forgetIconColors();
        Main.layoutManager._updateHotCorners();
        Main.layoutManager._queueUpdateRegions();
    }

    // ---- the bars ---------------------------------------------------------

    /** The first bar: the one with the number keys. */
    get primary() {
        return this.views.find(v => v.isPrimary) ?? this.views[0] ?? null;
    }

    _build() {
        const {options} = this;
        const screens = readScreens();
        if (!screens.length)
            return;     // no screen right now; monitors-changed comes when there is
        const first = primaryScreen(screens, options.get('primary-monitor'));
        const main = !options.get('stockgs-keep-top-panel');
        for (const screen of screens) {
            const primary = screen === first;
            if (!primary && !options.get('multi-monitors'))
                continue;
            const view = new BarPanel(this, screen, {main: main && primary, primary});
            try {
                view.open();
                this.views.push(view);
            } catch (e) {
                console.error(`Everbar: no bar on screen ${screen.index}: ${e}\n${e.stack}`);
                view.destroy();
            }
        }
        this.placed();
        Main.layoutManager._updateHotCorners();
        this._published.set(this.views);
    }

    _takeDown() {
        this.previews?.close(true);
        for (const view of (this.views ?? []).reverse())
            view.destroy();
        this.views = [];
        // GNOME puts its bar back where it was.
        Main.layoutManager._updateBoxes();
    }

    _rebuild() {
        this._takeDown();
        this._build();
        this.hotkeys?.refresh();
        this.previews?.refill();
    }

    /** A bar moved to another edge or changed its size. */
    placed() {
        this.overview?.update();
        this.desktopIcons?.update(this.views);
        for (const view of this.views) {
            for (const mirror of Object.values(view.mirrors ?? {}))
                mirror.fit();
        }
    }

    /** Whether GNOME's own bar stands at the side. */
    get mainStands() {
        return this.views?.find(v => v.main)?.vertical ?? false;
    }

    emitChanged() {
        Main.layoutManager._updateHotCorners();
        this._published.set(this.views);
    }

    taskbarChanged(taskbar) {
        this.hotkeys?.refresh();
        if (this.previews?.button?.taskbar === taskbar)
            this.previews.refill();
    }

    viewOf(actor) {
        return actor ? this.views.find(v => v.panel === actor || v.panel.contains(actor)) ?? null : null;
    }

    // ---- GNOME expects its bar at the top ---------------------------------

    _changeGnome() {
        const bar = this;
        const inject = this._inject;
        const main = () => bar.views.find(v => v.main);

        inject.overrideMethod(Main.panel.constructor.prototype, 'vfunc_allocate', original => function (box) {
            const view = this === Main.panel ? main() : null;
            if (view)
                view.allocate(box);
            else
                original.call(this, box);
        });
        const layout = Main.layoutManager.constructor.prototype;
        inject.overrideMethod(layout, '_updateBoxes', original => function (...args) {
            original.apply(this, args);
            main()?.replace();
        });
        // GNOME's debugging window drops down from its bar, wherever that is.
        inject.overrideMethod(LookingGlass.prototype, '_resize', original => function (...args) {
            original.apply(this, args);
            const view = main();
            if (!view)
                return;
            const wrong = this._targetY - Main.layoutManager.primaryMonitor.y -
                (view.edge === 'TOP' ? view.panelBox.height : 0);
            this._hiddenY -= wrong;
            this._targetY -= wrong;
            this.y -= wrong;
            this._objInspector.y -= wrong;
        });
        // GNOME keeps the pointer from slipping to the next screen beside its bar. Only at the top does that help.
        inject.overrideMethod(layout, '_updatePanelBarrier', original => function (...args) {
            const view = main();
            if (!view || view.edge === 'TOP')
                original.apply(this, args);
            else
                this._destroyPanelBarrier();
        });
        // The hot corner's wall is as high as the bar, which for a bar at the side would be the whole screen.
        inject.overrideMethod(HotCorner.prototype, 'setBarrierSize', original => function (size) {
            original.call(this, Math.min(size, 48 * (main()?.scale ?? 1)));
        });
        // Menus open away from the bar, whichever edge it is on.
        inject.overrideMethod(PopupMenu.PopupMenu.prototype, 'open', original => function (...args) {
            const view = bar.viewOf(this.sourceActor);
            if (view && !this.isOpen) {
                view.hiding.revealAndHold(0, true);
                const box = this._boxPointer;
                if (box && box._userArrowSide !== SIDES[view.edge]) {
                    if (!bar._sides.has(this)) {
                        bar._sides.set(this, box._userArrowSide);
                        bar.scope.connect(this, 'destroy', () => bar._sides?.delete(this));
                    }
                    box.updateArrowSide(SIDES[view.edge]);
                }
            }
            const changed = original.apply(this, args);
            if (view && changed !== false)
                fitMenu(this, view);
            view?.hiding.menuChanged();
            return changed;
        });
        inject.overrideMethod(PopupMenu.PopupMenu.prototype, 'close', original => function (...args) {
            const view = this.isOpen ? bar.viewOf(this.sourceActor) : null;
            const changed = original.apply(this, args);
            view?.hiding.menuChanged();
            return changed;
        });
    }

    // With a menu open, GNOME opens the next one as soon as the pointer is on its button. Some people want to click.
    _setMenuSwitching(on = this.options?.get('stockgs-panelbtn-click-only')) {
        const manager = Main.panel.menuManager;
        if (on && !this._hoverChange) {
            this._hoverChange = manager._changeMenu;
            manager._changeMenu = () => {};
        } else if (!on && this._hoverChange) {
            delete manager._changeMenu;
            this._hoverChange = null;
        }
    }
}
