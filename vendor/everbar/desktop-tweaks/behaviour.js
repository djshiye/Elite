// SPDX-License-Identifier: GPL-2.0-or-later
// How GNOME behaves: login, keys, new windows, pop-ups and switchers.
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import St from 'gi://St';
import {AppIcon, WindowIcon} from 'resource:///org/gnome/shell/ui/altTab.js';
import {BackgroundMenu} from 'resource:///org/gnome/shell/ui/backgroundMenu.js';
import {LookingGlass} from 'resource:///org/gnome/shell/ui/lookingGlass.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Ripples} from 'resource:///org/gnome/shell/ui/ripples.js';
import {SwitcherPopup} from 'resource:///org/gnome/shell/ui/switcherPopup.js';
import {WindowMenu, WindowMenuManager} from 'resource:///org/gnome/shell/ui/windowMenu.js';
import {WorkspaceSwitcherPopup} from 'resource:///org/gnome/shell/ui/workspaceSwitcherPopup.js';

import {giveBackStart, startOnDesktop} from '../shared/login.js';

const {START, CENTER, END} = Clutter.ActorAlign;
const SPEEDS = [1, 1, 0.01, 0.25, 0.5, 0.75, 1.5, 2, 3];
const CHANGED_KEY = 'changed-start-in-overview';

function setStart(tweak) {
    if (tweak.number('startup-status') !== 0) {
        giveBackStart(tweak.settings, CHANGED_KEY);
        return;
    }
    // Not for the lock screen, which also turns extensions off.
    tweak.add(() => Main.sessionMode.isLocked || giveBackStart(tweak.settings, CHANGED_KEY));
    startOnDesktop(tweak, tweak.settings, CHANGED_KEY);
}

function setAnimation(tweak) {
    const choice = tweak.number('animation');
    const settings = St.Settings.get();
    if (choice === 0) {
        settings.inhibit_animations();
        tweak.add(() => settings.uninhibit_animations());
    } else if (choice > 1) {
        tweak.set(settings, 'slow_down_factor', SPEEDS[choice]);
    }
}

function setSuperKey(tweak) {
    const isOn = tweak.isOn('overlay-key');
    if (isOn && tweak.isOn('double-super-to-appgrid'))
        return;
    tweak.silence(global.display, 'overlay-key');
    const {_a11ySettings: a11y} = Main.overview._overview.controls;
    if (isOn)
        tweak.connect(global.display, 'overlay-key', () => a11y.get_boolean('stickykeys-enable') || Main.overview.toggle());
}

function goToCallingWindow(tweak) {
    if (!tweak.isOn('window-demands-attention-focus'))
        return;
    const go = (_d, window) => {
        // GNOME has its “is ready” message up already, and takes it back as soon as the window is in use.
        if (window && !window.has_focus() && !window.is_skip_taskbar())
            Main.activateWindow(window);
    };
    tweak.connect(global.display, 'window-demands-attention', go, 'window-marked-urgent', go);
}

function openMaximized(tweak) {
    if (!tweak.isOn('window-maximized-on-create'))
        return;
    tweak.connect(global.display, 'window-created', (_d, window) => {
        if (window.get_window_type() !== Meta.WindowType.NORMAL || window.get_transient_for() || window.is_skip_taskbar())
            return;
        tweak.connect(window, 'shown', () => {
            tweak.release(window);
            if (window.can_maximize() && !window.is_fullscreen())
                window.maximize();
        });
    });
}

const {UP, DOWN, LEFT, RIGHT} = Meta.MotionDirection;
const OPPOSITE = new Map([[UP, DOWN], [DOWN, UP], [LEFT, RIGHT], [RIGHT, LEFT]]);

function goRound(tweak) {
    if (!tweak.isOn('workspace-wrap-around'))
        return;
    tweak.replace(Meta.Workspace.prototype, 'get_neighbor', original => function (direction) {
        const next = original.call(this, direction);
        if (next !== this)
            return next;
        // At the end: all the way back.
        let far = this;
        for (;;) {
            const before = original.call(far, OPPOSITE.get(direction) ?? direction);
            if (before === far)
                return far;
            far = before;
        }
    });
}

function moveOsd(tweak) {
    const choice = tweak.number('osd-position');
    if (!choice)
        return;
    const moved = new Set();
    const move = () => {
        for (const osd of Main.osdWindowManager._osdWindows.filter(w => !moved.has(w))) {
            moved.add(osd);
            const {x_align: x, y_align: y} = osd;
            osd.x_align = [START, CENTER, END][(choice - 1) % 3];
            osd.y_align = [START, END, CENTER][Math.floor((choice - 1) / 3)];
            tweak.connect(osd, 'destroy', () => moved.delete(osd));
            tweak.add(() => moved.has(osd) && osd.set({x_align: x, y_align: y}));
        }
    };
    // GNOME makes one for each new screen, before this is called.
    tweak.connect(Main.layoutManager, 'monitors-changed', move);
    move();
}

function moveBanners(tweak) {
    const choice = tweak.number('notification-banner-position');
    if (choice === 1)
        return;
    const {messageTray: tray} = Main;
    const {_bannerBin: bin} = tray;
    tweak.set(tray, 'bannerAlignment', [START, CENTER, END][choice % 3]);
    if (choice < 3)
        return;
    tweak.set(bin, 'y_align', END);
    // At the bottom they come and go from below.
    tweak.replace(tray, '_updateShowingNotification', original => function () {
        if (bin.y < 0)
            bin.y = -bin.y;
        original.call(this);
    });
    tweak.replace(tray, '_hideNotification', original => function (animate) {
        original.call(this, animate);
        bin.get_transition('y')?.set_to(bin.height);
    });
}

function setSwitcherSizes(tweak) {
    const app = tweak.number('alt-tab-icon-size');
    const picture = tweak.number('alt-tab-window-preview-size');
    const small = tweak.number('alt-tab-small-icon-size');
    if (app)
        tweak.replace(AppIcon.prototype, 'set_size', original => function () {
            original.call(this, app);
        });
    if (!picture && !small)
        return;
    tweak.replace(WindowIcon.prototype, '_init', original => function (window, mode) {
        original.call(this, window, mode);
        const [first, badge] = this._icon.get_children();
        // One icon and no picture of the window.
        if (first instanceof St.Icon)
            return;
        if (picture) {
            const size = picture * St.ThemeContext.get_for_stage(global.stage).scale_factor;
            const {source} = first;
            const scale = Math.min(1, size / source.width, size / source.height);
            this._icon.set_size(size, size);
            first.set_size(source.width * scale, source.height * scale);
        }
        if (small && badge)
            this._icon.replace_child(badge, this._createAppIcon(this.app, small));
    });
}

function setLookingGlassSize(tweak) {
    const wide = tweak.number('looking-glass-width');
    const high = tweak.number('looking-glass-height');
    if (!wide && !high)
        return;
    tweak.add(() => Main.lookingGlass?._resize());
    tweak.replace(LookingGlass.prototype, '_resize', original => function () {
        original.call(this);
        const {primaryMonitor: screen, panelBox} = Main.layoutManager;
        const width = wide ? screen.width * wide / 10 : this.width;
        const height = high ? screen.height * high / 10 : this.height;
        this._hiddenY = screen.y + panelBox.height - height;
        this._targetY = this._hiddenY + height;
        this.set({x: screen.x + (screen.width - width) / 2, y: this._hiddenY, width, height});
        this._objInspector.set_size(Math.floor(width * 0.8), Math.floor(height * 0.8));
        this._objInspector.set_position(this.x + Math.floor(width * 0.1), this._targetY + Math.floor(height * 0.1));
    });
    Main.lookingGlass?._resize();
}

/** A setting that, while off, keeps one of GNOME's methods from doing anything. */
const allowed = (key, object, method) => ({
    keys: [key], apply: tweak => tweak.isOn(key) || tweak.replace(object(), method, () => () => {}),
});

export const behaviour = [
    {keys: ['startup-status'], barHasIt: true, apply: setStart},
    {keys: ['animation'], apply: setAnimation},
    {keys: ['overlay-key', 'double-super-to-appgrid'], apply: setSuperKey},
    {keys: ['window-demands-attention-focus'], apply: goToCallingWindow},
    {keys: ['window-maximized-on-create'], apply: openMaximized},
    {keys: ['workspace-wrap-around'], apply: goRound},
    allowed('workspace-popup', () => WorkspaceSwitcherPopup.prototype, 'display'),
    allowed('osd', () => Main.osdWindowManager, '_showOsdWindow'),
    {keys: ['osd-position'], apply: moveOsd},
    {keys: ['notification-banner-position'], apply: moveBanners},
    {
        keys: ['switcher-popup-delay'],
        apply: tweak => tweak.isOn('switcher-popup-delay') ||
            tweak.replace(SwitcherPopup.prototype, 'show', original => function (...args) {
                const isOpen = original.apply(this, args);
                if (isOpen)
                    this._showImmediately();
                return isOpen;
            }),
    },
    {keys: ['alt-tab-icon-size', 'alt-tab-window-preview-size', 'alt-tab-small-icon-size'], apply: setSwitcherSizes},
    allowed('background-menu', () => BackgroundMenu.prototype, 'open'),
    {
        keys: ['ripple-box'],
        // The same rings show where the pointer is, for people who asked GNOME for that: those stay.
        apply: tweak => tweak.isOn('ripple-box') ||
            tweak.replace(Ripples.prototype, 'playAnimation', original => function (x, y) {
                if (!this._ripple1.has_style_class_name('ripple-box'))
                    original.call(this, x, y);
            }),
    },
    allowed('window-menu', () => WindowMenuManager.prototype, 'showWindowMenuForWindow'),
    {
        keys: ['window-menu-take-screenshot-button'],
        apply: tweak => tweak.isOn('window-menu-take-screenshot-button') ||
            tweak.replace(WindowMenu.prototype, '_buildMenu', original => function (window) {
                original.call(this, window);
                this.firstMenuItem?.destroy();
            }),
    },
    {keys: ['looking-glass-width', 'looking-glass-height'], apply: setLookingGlassSize},
    {keys: ['accent-color-icon'], apply: tweak => tweak.isOn('accent-color-icon') && tweak.look('everbar-accent-icons')},
    {keys: ['theme'], apply: tweak => tweak.isOn('theme') && tweak.look('everbar-softer')},
];
