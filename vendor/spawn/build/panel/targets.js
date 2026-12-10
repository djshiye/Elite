// PanelTargets: answers "which panels should carry the menu button RIGHT NOW?".
//
// Public API:
//   new PanelTargets(scope, {isMultiMonitor: () => boolean})
//   targets.start()                      connect to the shell; idempotent
//   targets.resolve(): Resolution        builds a fresh snapshot (re-reads global.dashToPanel
//                                        and global.azTaskbar) and validates every panel;
//                                        NEVER returns cached panel references; also re-binds
//                                        to the current emitters (see panel/emitterBinding.ts)
//   targets.onChanged(scope, cb)         cb() after the target set may have changed
//                                        (debounced 150 ms, owned by `scope`)
//   targets.notifyChanged()              request a (debounced) 'changed' manually
//   readPanelGlobals()                   the single place that touches global.dashToPanel /
//                                        global.azTaskbar
//   createIntellihideHold(scope)         IntellihideHold (panel/intellihide.ts) wired to the live
//                                        Dash to Panel panels and the pointer
//   createFullscreenReveal(scope)        FullscreenReveal (panel/fullscreenReveal.ts) wired to the shell's
//                                        own panel box and the live Dash to Panel panel boxes
//   pointInActor(actor, x, y)            is the stage point inside the actor's transformed box (true when unknown)
//   pointOverAnyPanel(x, y)              is the stage point inside one of the panel boxes (true when unknown); a
//                                        cheap pre-check that spares a stage pick for pointer motion elsewhere
//   panelClickDeps()                     PanelClickDeps (panel/panelClick.ts) for the live stage and panels
//   activatePanelButton(actor, button, press?)  pass the closing click on to a panelClickDeps().isButton actor
//                                        (panelClickAction: St.Button `clicked`, toggle a panel menu, run a
//                                        menu-less indicator's click action (the screen recorder), or replay
//                                        `press` to a tray icon that handles presses itself); true: it acted
//   forwardNextRelease(scope, actor, button)  a tray icon that got the closing press replayed also gets the
//                                        matching release (legacy tray icons click on release), unless the
//                                        shell delivers it there itself
//   passedContextMenu(actor)            the context menu a passed-on right click opened on a Dash to Panel app icon
//                                        (read once the click was activated), or null
//   openShellMenu(except?)              the shell / panel menu that is open right now (not `except`), or null
//   setPanelHover(actor, hover)          show / clear a panel button's hover look (HoverRelay in ui/menu.ts)
//   closeOtherShellPopups(keep?)         close the calendar / quick settings / any other open shell menu
//                                        (panel/shellPopups.ts) before Spawn opens
//   dtpWrapperOfPanel(panel)             the current Dash to Panel wrapper of an inner panel, or null
//
// Triggers for 'changed': extension-state-changed of Dash to Panel / App Icons Taskbar,
// 'panels-created' of the CURRENT emitter (re-bound whenever the emitter object is
// replaced, which Dash to Panel does on every enable), and monitors-changed.
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import { AZ_TASKBAR_UUID, DTP_UUID } from '../core/constants.js';
import { debounce } from '../core/debounce.js';
import { error } from '../core/log.js';
import { closeMenu } from '../ui/menuParams.js';
import { EmitterBindings } from './emitterBinding.js';
import { FullscreenReveal } from './fullscreenReveal.js';
import { panelClickAction } from './panelClick.js';
import { closeShellPopups, menusOfStatusArea } from './shellPopups.js';
import { IntellihideHold, wrapperOfPanel } from './intellihide.js';
import { isActorAlive, resolveTargets, } from './validate.js';
export const CHANGED_DEBOUNCE_MS = 150;
/** Re-reads the globals on every call: they are replaced whenever the extension restarts. */
export function readPanelGlobals() {
    const g = global;
    return { dashToPanel: g.dashToPanel, azTaskbar: g.azTaskbar };
}
function dtpPanels() {
    return readPanelGlobals().dashToPanel?.panels;
}
export function createIntellihideHold(scope) {
    return new IntellihideHold(scope, {
        panels: dtpPanels,
        pointer,
        watch: (s, onChange) => {
            // Pointer motion (the signal Dash to Panel 51 and the magnifier use) and fullscreen changes (the layout
            // manager is connected first, so monitor.inFullscreen is already updated when this runs).
            s.connect(global.backend.get_cursor_tracker(), 'position-invalidated', onChange);
            s.connect(global.display, 'in-fullscreen-changed', onChange);
        },
    });
}
function pointer() {
    const [x, y] = global.get_pointer();
    return [x, y];
}
/** The shell's top bar box (on the primary monitor) and every Dash to Panel panel box with its monitor. */
function panelBoxes() {
    const out = [];
    const panels = dtpPanels();
    if (Array.isArray(panels)) {
        for (const w of panels)
            out.push({ box: w?.panelBox, monitor: w?.monitor });
    }
    out.push({ box: Main.layoutManager.panelBox, monitor: Main.layoutManager.primaryMonitor });
    return out;
}
/**
 * Pause the shell's fullscreen tracking of a panel box Spawn shows over a fullscreen window (layout.js
 * `_updateActorVisibility` would hide it on the next 'in-fullscreen-changed'). Returns the undo, which puts tracking
 * back unless someone else (Dash to Panel's Overview / intellihide handling) changed it meanwhile.
 */
export function untrackFullscreen(box) {
    const tracked = Main.layoutManager._trackedActors;
    const data = Array.isArray(tracked) ? tracked.find(d => d?.actor === box) : undefined;
    if (!data || data.trackFullscreen !== true)
        return null;
    data.trackFullscreen = false;
    return () => {
        if (data.trackFullscreen === false)
            data.trackFullscreen = true;
    };
}
export function createFullscreenReveal(scope) {
    return new FullscreenReveal(scope, {
        panels: panelBoxes,
        overviewVisible: () => Main.overview.visible,
        alive: box => isActorAlive(box),
        untrack: untrackFullscreen,
    });
}
export function pointInActor(actor, x, y) {
    try {
        const a = actor;
        const [ax, ay] = a.get_transformed_position();
        const [w, h] = a.get_transformed_size();
        return x >= ax && y >= ay && x < ax + w && y < ay + h;
    }
    catch {
        return true;
    }
}
export function pointOverAnyPanel(x, y) {
    try {
        return panelBoxes().some(p => !p.box || pointInActor(p.box, x, y));
    }
    catch {
        return true;
    }
}
export function panelClickDeps() {
    return {
        panels: () => panelBoxes().map(p => p.box).filter(Boolean),
        actorAt: (x, y) => global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y),
        // PanelMenu.ButtonBox: every status-area indicator (PanelMenu.Button is one), also those without a menu,
        // like the screen recording stop button.
        isButton: actor => actor instanceof St.Button || actor instanceof PanelMenu.ButtonBox,
    };
}
/** The kind of a panelClickDeps().isButton actor (panel/panelClick.ts PanelButtonKind). */
export function panelButtonKind(actor) {
    if (actor instanceof St.Button)
        return { kind: 'launcher' };
    if (actor instanceof PanelMenu.ButtonBox && !(actor instanceof PanelMenu.Button)) {
        // An indicator without a menu (the screen recording / screen sharing stop buttons): it acts on its own
        // click gesture, or (an extension's) reads raw presses itself.
        const gesture = indicatorClickGesture(actor);
        if (!gesture)
            return { kind: 'raw' };
        const required = Number(gesture.required_button ?? 0);
        return { kind: 'action', gestureButton: Number.isFinite(required) ? required : 0 };
    }
    if (!(actor instanceof PanelMenu.Button))
        return null;
    if (actor === Main.panel.statusArea['activities'])
        return { kind: 'activities' };
    // GNOME 49+: a panel menu button opens its menu from a Clutter.ClickGesture. The AppIndicator extension's
    // tray icons (and legacy tray icons, and dummy-menu buttons) turn that gesture off and read raw presses.
    const gesture = actor._clickGesture;
    if (gesture && gesture.enabled === false)
        return { kind: 'raw' };
    const required = Number(gesture?.required_button ?? 0);
    return { kind: 'gesture', gestureButton: Number.isFinite(required) ? required : 0 };
}
/** The enabled click gesture a menu-less indicator acts on (its `_clickGesture`, else one among its actions), or null. */
function indicatorClickGesture(actor) {
    try {
        const own = actor._clickGesture;
        const ClickGesture = Clutter.ClickGesture;
        const found = own ?? (ClickGesture
            ? actor.get_actions().find(a => a instanceof ClickGesture)
            : undefined);
        return found && found.enabled !== false && typeof found.emit === 'function' ? found : null;
    }
    catch {
        return null;
    }
}
/**
 * Pass the click that closed the menu on to a panel button (panel/panelClick.ts). `press`: a copy of the
 * closing button-press event, replayed to a tray icon that handles presses itself. True when it acted.
 */
export function activatePanelButton(actor, button, press = null) {
    // Another Spawn button (a second panel's): run its own click action (it reads clicks from its own gesture).
    const own = actor?.handlePassedClick;
    if (typeof own === 'function') {
        own.call(actor, button);
        return true;
    }
    const action = panelClickAction(panelButtonKind(actor), button, press !== null);
    switch (action) {
        case 'clicked':
            actor.emit('clicked', button);
            return true;
        case 'overview':
            // Activities has a dummy menu (toggle() does nothing): it opens the Overview itself.
            Main.overview.toggle();
            return true;
        case 'toggle': {
            const menu = actor?.menu;
            if (typeof menu?.toggle !== 'function')
                return false;
            menu.toggle();
            return true;
        }
        case 'recognize': {
            // The indicator's own click handler (the screen recorder's: stop the recording) is connected to its
            // gesture's `recognize`, which the grab kept from firing: fire it now.
            const gesture = indicatorClickGesture(actor);
            if (!gesture)
                return false;
            gesture.emit?.('recognize');
            return true;
        }
        case 'context': {
            // A Dash to Panel app icon: the same call its own right-click handler makes.
            const popup = actor?.popupMenu;
            if (typeof popup !== 'function')
                return false;
            popup.call(actor);
            return true;
        }
        case 'replay':
            // Delivered like the real press (the `event` signal, then `button-press-event`), so the tray icon's own
            // handler decides: open its menu, activate the app, secondary-activate on a middle click.
            actor.event(press, false);
            return true;
        default:
            return false;
    }
}
/** The context menu a passed-on right click opened on an app icon (its `_menu`, or the shell menu now open). */
export function passedContextMenu(actor) {
    const own = actor?._menu;
    return own?.isOpen ? own : openShellMenu();
}
/** True when passing `button` on to `actor` opens its own context menu (it has one, see activatePanelButton). */
export function opensContextMenu(actor, button) {
    return panelClickAction(panelButtonKind(actor), button, false) === 'context'
        && typeof actor?.popupMenu === 'function';
}
/** How long after the closing press its release is still forwarded (a long press is not a click anymore). */
export const RELEASE_FORWARD_MS = 2000;
/**
 * The release of the press that closed the menu goes to the closed popup's grab, not to the tray icon under
 * the pointer (not even a stage handler sees it), so a legacy (XEmbed) tray icon, which clicks its app on release, would never fire. Forward the
 * next release of `button` to `actor` (after the replayed press, on idle), unless it reached `actor` anyway.
 */
export function forwardNextRelease(scope, actor, button) {
    const watch = scope.child('forward release');
    try {
        const target = actor;
        let delivered = false;
        watch.connect(target, 'button-release-event', () => {
            delivered = true;
            return Clutter.EVENT_PROPAGATE;
        });
        // An event filter sees the release before any grab routing does (a stage handler never gets it).
        const filters = Clutter.Event;
        let pending = false;
        const id = filters.add_filter(global.stage, (event) => {
            if (pending || event.type() !== Clutter.EventType.BUTTON_RELEASE || event.get_button() !== button)
                return Clutter.EVENT_PROPAGATE;
            pending = true;
            const release = typeof event.copy === 'function' ? event.copy() : event;
            watch.idle(() => {
                const forward = !delivered && isActorAlive(target);
                watch.dispose();
                if (forward)
                    target.event(release, false);
            });
            return Clutter.EVENT_PROPAGATE;
        });
        watch.add(() => filters.remove_filter(id), 'release filter');
        watch.timeout(RELEASE_FORWARD_MS, () => watch.dispose());
    }
    catch (e) {
        error('cannot forward the release to a tray icon', e);
        watch.dispose();
    }
}
function shellPopupDeps() {
    return {
        menus: () => {
            const menus = menusOfStatusArea(Main.panel.statusArea);
            // Every panel's menu manager knows the menu that holds its grab right now (also one that is not an
            // indicator's: a Dash to Panel app's context menu).
            const wrappers = dtpPanels();
            const panels = [Main.panel, ...(Array.isArray(wrappers) ? wrappers.map(w => w?.panel) : [])];
            for (const panel of panels) {
                const active = panel?.menuManager?.activeMenu;
                if (active)
                    menus.push(active);
            }
            return menus;
        },
        close: menu => closeMenu(menu, false),
    };
}
/** The shell / panel menu that is open now (the one that took over from `except`), or null. */
export function openShellMenu(except = null) {
    try {
        for (const menu of shellPopupDeps().menus()) {
            if (menu && menu !== except && menu.isOpen)
                return menu;
        }
    }
    catch (e) {
        error('cannot read the open shell menu', e);
    }
    return null;
}
/** Show (or clear) the hover look of a panel button under Spawn's grab, which keeps crossing events from it. */
export function setPanelHover(actor, hover) {
    try {
        if (actor instanceof St.Widget && isActorAlive(actor))
            actor.hover = hover;
    }
    catch {
        // a button going away: nothing to show
    }
}
/** Closes every other open shell menu (not those in `keep`), without animation. Returns how many it closed. */
export function closeOtherShellPopups(keep = []) {
    return closeShellPopups(shellPopupDeps(), keep);
}
export function dtpWrapperOfPanel(panel) {
    return wrapperOfPanel(dtpPanels(), panel);
}
const PROVIDERS = [
    { kind: 'dtp', uuid: DTP_UUID, global: 'dashToPanel' },
    { kind: 'aztaskbar', uuid: AZ_TASKBAR_UUID, global: 'azTaskbar' },
];
export class PanelTargets {
    _scope;
    _options;
    _listeners = new Set();
    _bindings;
    _changed;
    _started = false;
    constructor(scope, options) {
        this._scope = scope;
        this._options = options;
        this._changed = debounce(scope, CHANGED_DEBOUNCE_MS, () => this._emit());
        this._bindings = new EmitterBindings(() => {
            const globals = readPanelGlobals();
            return Object.fromEntries(PROVIDERS.map(p => [p.kind, globals[p.global]]));
        }, () => this._changed.call());
        scope.add(() => {
            this._bindings.clear();
            this._listeners.clear();
            this._started = false;
        }, 'PanelTargets');
    }
    start() {
        if (this._started)
            return;
        this._started = true;
        try {
            this._scope.connect(Main.extensionManager, 'extension-state-changed', (_m, extension) => {
                if (!PROVIDERS.some(p => p.uuid === extension?.uuid))
                    return;
                this._bindings.sync();
                this._changed.call();
            });
        }
        catch (e) {
            error('cannot watch extension-state-changed', e);
        }
        try {
            this._scope.connect(Main.layoutManager, 'monitors-changed', () => this._changed.call());
        }
        catch (e) {
            error('cannot watch monitors-changed', e);
        }
        this._bindings.sync();
    }
    onChanged(scope, cb) {
        this._listeners.add(cb);
        scope.add(() => this._listeners.delete(cb), 'PanelTargets listener');
    }
    notifyChanged() {
        this._changed.call();
    }
    resolve() {
        // Every reconcile/retry re-binds to the CURRENT emitter: the shell's extension rebase
        // swaps emitters without any extension-state-changed.
        if (this._started)
            this._bindings.sync();
        const globals = readPanelGlobals();
        const extensions = PROVIDERS.map(p => ({
            kind: p.kind,
            state: this._extensionState(p.uuid),
            emitter: globals[p.global],
        }));
        let primaryMonitorIndex;
        try {
            primaryMonitorIndex = Main.layoutManager.primaryIndex;
        }
        catch {
            primaryMonitorIndex = 0;
        }
        return resolveTargets({
            main: Main.panel,
            extensions,
            multiMonitor: this._options.isMultiMonitor(),
            primaryMonitorIndex,
        });
    }
    _extensionState(uuid) {
        try {
            return Main.extensionManager.lookup(uuid)?.state;
        }
        catch {
            return undefined;
        }
    }
    _emit() {
        // Iterate a copy: a listener may unsubscribe while we notify.
        for (const cb of [...this._listeners]) {
            try {
                cb();
            }
            catch (e) {
                error('PanelTargets listener threw', e);
            }
        }
    }
}
