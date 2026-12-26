// SPDX-License-Identifier: GPL-2.0-or-later
// Window memory: an app's windows open where they were, at the size they had.
//
// A window's place is read a moment after it last changed, and right before it closes if that moment hasn't passed.
// Where GNOME puts windows because a screen was unplugged is never written down: such a window is "away", and goes
// home when its screen is back, unless a person moves it in the meantime.
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Scope} from '../shared/scope.js';
import {readScreens} from '../shared/screens.js';
import {fits} from './patterns.js';
import {centred, fitInto, screenOf, targetRect} from './placement.js';
import {QuickSwitch} from './quickSwitch.js';
import {
    MAX_WINDOWS, OPTIONS, cleanName, keepPlace, optionsFor, parsePlaces, parseRules, placeFor, placeName, placesText,
    ruleFor, rulesText, setOfScreens,
} from './rules.js';
import {WindowMenuPart} from './windowMenu.js';

// In milliseconds.
const READ_DELAY = 400;         // after the last change of a window
const SETTLE_DELAY = 80;        // some apps ask for a size of their own right after they open
const OPENING_TIME = 600;       // until then, changes are the app's own
const TITLE_TIME = 3000;        // until then, a window that gets another title can still go to a rule's place
const UNSEEN_TIME = 300;        // the longest that a window stays unseen while it takes the size it had
const HOME_DELAY = 300;         // after the screens changed, before windows are sent home
const SCREENS_DELAY = 1500;     // GNOME moves windows around for a while after the screens changed

// What was known about the open windows when Everbar went off, by window id: GNOME turns extensions off for the
// lock screen, and screens are often unplugged while it is locked.
const lastSession = new Map();

const rectOf = window => {
    const {x, y, width: w, height: h} = window.get_frame_rect();
    return {x, y, w, h};
};
const isFloating = window => window.get_maximize_flags() === 0 && !window.is_fullscreen();
// GNOME can show the windows on other screens on every workspace, whether a person wants that of them or not.
const isStuckByScreen = window => Meta.prefs_get_workspaces_only_on_primary() && !window.is_on_primary_monitor();
const isSame = (a, b) => ['x', 'y', 'w', 'h'].every(k => a[k] === b[k]);

export class WindowMemory {
    constructor(settings, host) {
        this._settings = settings;
        this.host = host;
    }

    enable() {
        this._scope = new Scope();
        this._windows = new Map();
        this._screens = readScreens();
        this._screensTimers = [];
        this._readSettings();
        this._settings.reset('request');

        this._scope.connect(this._settings, 'changed', () => this._readSettings(), 'changed::request', () => this._answer());
        this._scope.connect(global.display,
            'window-created', (_d, window) => this._track(window),
            // A maximised window says that it moved before GNOME knows which screen it is on.
            'window-entered-monitor', (_d, _index, window) => this._arrived(this._windows.get(window)),
            'grab-op-end', (_d, window) => this._movedByHand(window));
        this._scope.connect(global.window_manager, 'map', (_wm, actor) => this._opened(actor.meta_window));
        this._scope.connect(Main.layoutManager, 'monitors-changed', () => this._screensChanged());

        for (const {meta_window: window} of global.get_window_actors()) {
            const known = this._track(window);
            if (!known)
                continue;
            const {name, slot, place = null, isAway = false} = lastSession.get(window.get_id()) ?? {};
            Object.assign(known, {place, isAway, isOpen: true}, name === known.name ? {slot} : {});
        }
        lastSession.clear();
        this._findHomes();
        this._sendHome();

        Main.wm.addKeybinding('restore-all-shortcut', this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL, () => this.restoreAll());
        this._scope.add(() => Main.wm.removeKeybinding('restore-all-shortcut'));
        for (const [key, name, Extra] of [
            ['show-in-window-menu', '_windowMenu', WindowMenuPart], ['show-in-quick-settings', '_quickSwitch', QuickSwitch],
        ]) {
            const show = isShown => {
                this[name]?.destroy();
                this[name] = isShown ? new Extra(this, this._settings) : null;
            };
            this._scope.settings(this._settings, [key], () => show(this._settings.get_boolean(key)));
            this._scope.add(() => show(false));
            show(this._settings.get_boolean(key));
        }
    }

    disable() {
        for (const known of this._windows.values()) {
            this._show(known);
            if (known.reading)
                this._read(known);
            const {name, slot, place, isAway} = known;
            lastSession.set(known.window.get_id(), {name, slot, place, isAway});
        }
        this._scope.dispose();
        this._windows.clear();
    }

    _readSettings() {
        this._options = Object.fromEntries(OPTIONS.map(key => [key, this._settings.get_boolean(key)]));
        this._isOnlyRules = this._settings.get_boolean('only-rules');
        this._isPaused = this._settings.get_boolean('paused');
        const text = this._settings.get_string('saved-states');
        if (text !== this._savedText) {
            this._savedText = text;
            this._places = parsePlaces(text);
        }
        const rules = this._settings.get_string('per-app-rules');
        if (rules !== this._rulesText) {
            this._rulesText = rules;
            this._rules = parseRules(rules);
            // An open window stays where it is. What it does from now on goes by the new rules.
            for (const known of this._windows.values()) {
                this._name(known);
                this._changed(known);
            }
        }
    }

    /** What applies to a window: its settings, or null when it is left alone. */
    _optionsOf({app, rule}) {
        return this._isPaused || !app && !rule ? null : optionsFor(this._options, this._rules, rule, this._isOnlyRules);
    }

    /** What the settings window asks for, with the number of windows it was done for as the answer. */
    _answer() {
        const [, what, name] = this._settings.get_string('request').match(/^(restore|save)(?::(.*))?$/s) ?? [];
        if (what)
            this._settings.set_string('request', `done:${what === 'restore' ? this.restoreAll() : this.saveAll(name)}`);
    }

    // ---- windows ----------------------------------------------------------

    /** What is known about a window from now on; null for anything that isn't an app's own window. */
    _track(window) {
        if (this._windows.has(window))
            return this._windows.get(window);
        if (window.get_window_type() !== Meta.WindowType.NORMAL || window.is_override_redirect() ||
            window.is_skip_taskbar() || window.get_transient_for())
            return null;
        const known = {
            window,
            app: '',
            rule: null,             // the name of the rule for it
            name: null,             // what its places go by
            slot: 0,
            place: null,            // where it belongs, as it is written down
            target: null,           // where it is on its way to while it opens
            goal: -1,               // and the number of that screen
            isOpen: false,
            isAway: false,
            reading: 0,
            timers: [],
            isUnseen: false,        // what it draws is see-through for now
        };
        this._windows.set(window, known);
        this._name(known);
        const changed = () => this._changed(known);
        this._scope.connect(window,
            'position-changed', () => this._moved(known), 'size-changed', () => this._resized(known), 'workspace-changed', changed,
            'notify::maximized-horizontally', changed, 'notify::maximized-vertically', changed,
            'notify::minimized', changed, 'notify::above', changed, 'notify::on-all-workspaces', changed,
            'notify::wm-class', () => this._renamed(known),
            'notify::title', () => this._renamed(known),
            // It still has its place, its state and its workspace now; at 'unmanaged' it no longer does.
            'unmanaging', () => this._closed(known));
        return known;
    }

    _name(known) {
        const {window} = known;
        known.app = cleanName(window.get_wm_class() || window.get_wm_class_instance());
        known.rule = ruleFor(this._rules, {app: known.app, title: window.get_title() ?? ''}, fits);
        const name = placeName(known.rule, known.app);
        if (name === known.name)
            return;
        known.name = name;
        const taken = new Set([...this._windows.values()].filter(k => k !== known && k.name === name).map(k => k.slot));
        // One more than there are places for gets none: it must not take another window's.
        known.slot = 0;
        while (taken.has(known.slot) && known.slot < MAX_WINDOWS)
            known.slot++;
    }

    // Some apps say who they are, or what is in their window, only once it is there. After that a title changes all
    // the time, and a window that a person is using doesn't jump to another place for it.
    _renamed(known) {
        if (known.isSettled)
            return;
        const {name} = known;
        this._name(known);
        if (known.name !== name && known.isMapped && (!known.isOpen || known.name !== known.app))
            this._open(known);
    }

    _opened(window) {
        const known = this._track(window);
        // A window made into the desktop after it was created (desktop icons) has no place to remember.
        if (known && window.get_window_type() === Meta.WindowType.DESKTOP) {
            this._forgetTimers(known);
            this._windows.delete(window);
            this._scope.release(window);
            return;
        }
        // 'map' comes again when a window returns from being minimised.
        if (!known || known.isMapped || known.isOpen)
            return;
        known.isMapped = true;
        known.settling = this._scope.timeout(TITLE_TIME, () => this._settled(known));
        if (known.app || known.rule)
            this._open(known);
    }

    _closed(known) {
        if (known.reading)
            this._read(known);
        this._forgetTimers(known);
        this._settled(known);
        this._windows.delete(known.window);
        this._scope.release(known.window);
    }

    _movedByHand(window) {
        const known = this._windows.get(window);
        if (!known)
            return;
        known.isAway = false;
        this._settled(known);
        this._isOpen(known);
    }

    _settled(known) {
        known.settling = this._scope.cancel(known.settling);
        known.isSettled = true;
    }

    _forgetTimers(known) {
        this._show(known);
        known.timers.forEach(id => this._scope.cancel(id));
        known.timers = [];
        known.reading = this._scope.cancel(known.reading);
    }

    // ---- reading ----------------------------------------------------------

    _changed(known) {
        if (!known.isOpen || known.isAway || this._screensTimers.length)
            return;
        this._scope.cancel(known.reading);
        known.reading = this._scope.timeout(READ_DELAY, () => this._read(known));
    }

    /** Reads where a window is. It is written down unless the places are locked; with `isWanted`, then too. */
    _read(known, isWanted = false) {
        known.reading = this._scope.cancel(known.reading);
        const {window, name, slot} = known;
        const screen = this._screens[window.get_monitor()];
        if (!screen || window.is_fullscreen())
            return false;
        // A maximised window keeps the size and place it goes back to.
        const isPlaced = isFloating(window);
        if (!isPlaced && !known.place)
            return false;
        const place = {...known.place};
        if (isPlaced || place.abs) {
            const area = this._areaOf(screen);
            const rect = isPlaced ? rectOf(window) : fitInto(place, area);
            Object.assign(place, {x: rect.x - area.x, y: rect.y - area.y, w: rect.w, h: rect.h});
            delete place.abs;
        }
        place.m = screen.id;
        place.a = setOfScreens(this._screens);
        delete place.mi;
        place.ws = window.get_workspace()?.index() ?? 0;
        for (const [flag, on] of [['mx', window.is_maximized()], ['mn', window.minimized],
            ['ab', window.is_above()], ['st', isStuckByScreen(window) ? place.st : window.is_on_all_workspaces()]]) {
            delete place[flag];
            if (on)
                place[flag] = 1;
        }
        known.place = place;

        const options = this._optionsOf(known);
        if (!options || options.locked && !isWanted || slot >= MAX_WINDOWS)
            return false;
        keepPlace(this._places, name, slot, place);
        this._write();
        return true;
    }

    _write() {
        const text = placesText(this._places);
        if (text === this._savedText)
            return;
        this._savedText = text;
        this._settings.set_string('saved-states', text);
    }

    // ---- opening ----------------------------------------------------------

    _open(known) {
        this._forgetTimers(known);
        const {window, name, slot} = known;
        known.isOpen = false;
        known.timers.push(this._scope.timeout(OPENING_TIME, () => this._isOpen(known)));
        const options = this._optionsOf(known);
        const place = options && placeFor(this._places, name, slot, this._screens);
        if (!place) {
            if (options)
                this._center(known, options);
            return;
        }

        known.place = {...place};
        const home = screenOf(place, this._screens);
        known.isAway = !home;
        const screen = home ?? this._screens[Main.layoutManager.primaryIndex];
        if (!screen)
            return;
        // First, so that it only makes way for the windows it will be with.
        if (options['restore-workspace'])
            this._setWorkspace(window, place.ws, options['switch-to-workspace']);
        if (options['restore-maximized'] && !place.mx && window.is_maximized())
            window.unmaximize();
        known.target = targetRect(place, rectOf(window), this._areaOf(screen), options, this._othersOn(screen, known));
        this._go(known, screen, !options['restore-position'], () => this._setState(window, place, options));
    }

    /** A window that has no place yet starts in the middle, as an app can't choose where it opens. */
    _center(known, options) {
        const screen = this._screens[known.window.get_monitor()];
        if (!screen || !options['center-new'] || !options['restore-position'] || !isFloating(known.window))
            return;
        known.target = centred(rectOf(known.window), this._areaOf(screen),
            options['avoid-overlap'] ? this._othersOn(screen, known) : []);
        this._go(known, screen);
    }

    _go(known, screen, keepsScreen = false, setState = () => {}) {
        const {window} = known;
        const wasMaximized = window.is_maximized();
        this._put(window, known.target, screen, keepsScreen);
        setState();
        known.goal = keepsScreen ? window.get_monitor() : screen.index;
        if (window.is_maximized() ? !wasMaximized || !this._isThere(known) : !isSame(rectOf(window), known.target))
            this._hide(known);
        known.timers.push(this._scope.timeout(SETTLE_DELAY, () => {
            if (isFloating(window) && !isSame(rectOf(window), known.target))
                this._put(window, known.target, screen, keepsScreen);
        }));
    }

    // An app draws its window at the new size a moment after it was asked to. Until then the window would be seen at
    // the wrong place. The window itself is left alone, because GNOME and others animate it while it opens.
    _hide(known) {
        known.isUnseen = true;
        this._setParts(known, 0);
        known.timers.push(this._scope.timeout(UNSEEN_TIME, () => this._show(known)));
    }

    _show(known) {
        if (known.isUnseen)
            this._setParts(known, 255);
        known.isUnseen = false;
    }

    _setParts({window}, opacity) {
        window.get_compositor_private()?.get_children().forEach(part => (part.opacity = opacity));
    }

    /** Whether a window has got where it goes: its screen, and there all of its place. */
    _isThere({window, goal, target}) {
        const screen = this._screens[goal];
        if (!screen || window.get_monitor() !== goal)
            return false;
        const rect = rectOf(window);
        const area = this._areaOf(screen);
        return window.is_maximized() ? rect.x === area.x && rect.w === area.width : isSame(rect, target);
    }

    _arrived(known) {
        if (known?.isUnseen && this._isThere(known))
            this._show(known);
    }

    _moved(known) {
        this._arrived(known);
        this._changed(known);
    }

    // The app may well have chosen a size of its own, but on the wrong screen it isn't done.
    _resized(known) {
        if (known.isUnseen && known.window.get_monitor() === known.goal)
            this._show(known);
        this._changed(known);
    }

    _isOpen(known) {
        this._show(known);
        known.timers.forEach(id => this._scope.cancel(id));
        known.timers = [];
        known.target = null;
        known.isOpen = true;
        this._changed(known);
    }

    _areaOf(screen) {
        return Main.layoutManager.getWorkAreaForMonitor(screen.index);
    }

    _othersOn(screen, known) {
        const workspace = known.window.get_workspace();
        return [...this._windows.values()]
            .filter(({window}) => window !== known.window && !window.minimized && isFloating(window) &&
                window.get_monitor() === screen.index && window.located_on_workspace(workspace))
            .map(other => other.target ?? rectOf(other.window));
    }

    _put(window, rect, screen, keepsScreen = false) {
        const isElsewhere = window.get_monitor() !== screen.index;
        if (isFloating(window)) {
            // First only the place: a new size waits for the app, and until then the window would still be on the
            // screen where it opened, and be maximised there.
            if (isElsewhere && window.allows_move())
                window.move_frame(false, rect.x, rect.y);
            if (window.allows_resize())
                window.move_resize_frame(false, rect.x, rect.y, rect.w, rect.h);
            else if (window.allows_move())
                window.move_frame(false, rect.x, rect.y);
        } else if (!keepsScreen && isElsewhere) {
            // An app that opens maximised stays so, on the screen it was on.
            window.move_to_monitor(screen.index);
        }
    }

    _setWorkspace(window, index, follow) {
        const manager = global.workspace_manager;
        if (index === undefined || window.is_on_all_workspaces())
            return;
        // GNOME adds workspaces as they fill up: the last one is the nearest there is.
        const workspace = manager.get_workspace_by_index(Math.min(index, manager.get_n_workspaces() - 1));
        window.change_workspace(workspace);
        if (follow)
            workspace.activate_with_focus(window, global.get_current_time());
    }

    _setState(window, place, options) {
        if (options['restore-maximized'] && place.mx && window.can_maximize())
            window.maximize();
        if (options['restore-above'] && Boolean(place.ab) !== window.is_above())
            place.ab ? window.make_above() : window.unmake_above();
        if (options['restore-sticky'] && Boolean(place.st) !== window.is_on_all_workspaces())
            place.st ? window.stick() : window.unstick();
        if (options['restore-minimized'] && place.mn && window.can_minimize())
            window.minimize();
    }

    // ---- when a person asks -----------------------------------------------

    /**
     * Puts every open window that has a saved place back there, without going to another workspace. Returns how many.
     * Windows that aren't locked have their place where they are, so this is mostly for the ones that are.
     */
    restoreAll() {
        const all = [...this._windows.values()].filter(known => this._restore(known));
        return all.length;
    }

    _restore(known) {
        const {window, name, slot} = known;
        const options = this._optionsOf(known);
        const place = options && placeFor(this._places, name, slot, this._screens, true);
        const screen = place && screenOf(place, this._screens);
        // Half a screen isn't a place that is saved, so only a locked window leaves it.
        const isTiled = !window.is_maximized() && !isFloating(window);
        if (!screen || window.is_fullscreen() || isTiled && !options.locked)
            return false;
        this._forgetTimers(known);
        known.place = {...place};
        known.isAway = false;
        if (options['restore-workspace'])
            this._setWorkspace(window, place.ws, false);
        if (options['restore-minimized'] && !place.mn && window.minimized)
            window.unminimize();
        if (!isFloating(window) && !place.mx)
            window.unmaximize();
        const rect = targetRect(place, rectOf(window), this._areaOf(screen), {...options, 'avoid-overlap': false});
        this._put(window, rect, screen, !options['restore-position']);
        this._setState(window, place, options);
        return true;
    }

    /** Writes down where the open windows with this name are now, locked or not. Returns how many. */
    saveAll(name) {
        return [...this._windows.values()].filter(known => (known.rule ?? known.app) === name)
            .filter(known => this._save(known)).length;
    }

    _save(known) {
        known.isAway = false;
        return this._read(known, true);
    }

    /** For the window's own menu: what applies to it, or null for a window that never has a place. */
    look(window) {
        const known = this._windows.get(window);
        if (!known || !known.app && !known.rule)
            return null;
        const {app, rule} = known;
        const options = {...this._options, ...this._rules.get(rule)};
        return {app, rule, options, usual: this._options, takesPart: this._optionsOf(known) !== null, isPaused: this._isPaused};
    }

    saveNow(window) {
        const known = this._windows.get(window);
        return known ? this._save(known) : false;
    }

    /** Whether a window has a place of its own, for the screens that are connected or others. */
    hasPlace(window) {
        const known = this._windows.get(window);
        return Boolean(known && this._places.get(known.name)?.[known.slot]);
    }

    /** Changes the rules: change(rules) gets them as a Map. */
    changeRules(change) {
        const rules = new Map(this._rules);
        change(rules);
        this._settings.set_string('per-app-rules', rulesText(rules));
    }

    /** What was saved under a rule's name goes with the rule. */
    forget(name) {
        if (this._places.delete(name))
            this._write();
    }

    // ---- screens ----------------------------------------------------------

    _screensChanged() {
        this._screens = readScreens();
        this._screensTimers.forEach(id => this._scope.cancel(id));
        // From here on, until GNOME is done, nothing that happens to a window is written down.
        for (const known of this._windows.values())
            known.reading = this._scope.cancel(known.reading);
        this._findHomes();
        this._screensTimers = [
            this._scope.timeout(HOME_DELAY, () => this._sendHome()),
            this._scope.timeout(SCREENS_DELAY, () => {
                this._screensTimers = [];
            }),
        ];
    }

    _findHomes() {
        for (const known of this._windows.values()) {
            if (!known.place)
                continue;
            const wasAway = known.isAway;
            known.isAway = !screenOf(known.place, this._screens);
            known.goesHome = (known.goesHome || wasAway) && !known.isAway;
        }
    }

    _sendHome() {
        for (const known of this._windows.values()) {
            const {window, place} = known;
            const screen = known.isAway ? this._screens[window.get_monitor()] : place && screenOf(place, this._screens);
            if (!screen || !known.isAway && !known.goesHome || !this._optionsOf(known))
                continue;
            known.goesHome = false;
            const area = this._areaOf(screen);
            this._put(window, known.isAway ? fitInto(rectOf(window), area)
                : targetRect(place, rectOf(window), area, {'restore-size': true, 'restore-position': true}), screen);
        }
    }
}
