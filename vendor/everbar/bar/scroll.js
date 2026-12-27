// SPDX-License-Identifier: GPL-2.0-or-later
// The scroll wheel over the bar and over an app.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';

const NOTCH = 1;    // smooth scrolling (a touchpad) adds up to one step of a wheel
const PAUSE_MS = 250;
let smooth = 0, smoothTime = 0;

/** -1 (up, left), 1 (down, right) or 0 while a touchpad hasn't moved far enough. */
export function stepOf(event) {
    // A wheel sends every notch twice: as a step, and as a smooth movement made up from it.
    if (event.is_pointer_emulated())
        return 0;
    switch (event.get_scroll_direction()) {
    case Clutter.ScrollDirection.UP:
    case Clutter.ScrollDirection.LEFT:
        return -1;
    case Clutter.ScrollDirection.DOWN:
    case Clutter.ScrollDirection.RIGHT:
        return 1;
    case Clutter.ScrollDirection.SMOOTH: {
        const [dx, dy] = event.get_scroll_delta();
        const now = GLib.get_monotonic_time() / 1000;
        if (now - smoothTime > PAUSE_MS)
            smooth = 0;
        smoothTime = now;
        smooth += Math.abs(dy) >= Math.abs(dx) ? dy : dx;
        if (Math.abs(smooth) < NOTCH)
            return 0;
        const step = Math.sign(smooth);
        smooth = 0;
        return step;
    }
    default:
        return 0;
    }
}

let last = 0;

/** At most one step each `delay` ms. */
function tooSoon(delay) {
    const now = GLib.get_monotonic_time() / 1000;
    if (now - last < delay)
        return true;
    last = now;
    return false;
}

export function scrollBar(view, event) {
    const {options, taskbar, bar} = view;
    const [x, y] = event.get_coords();
    const under = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
    const button = taskbar.buttons.find(b => b === under || b.contains(under));

    if (button) {
        const action = options.get('scroll-icon-action');
        if (action !== 'PASS_THROUGH' && action !== 'NOTHING') {
            const step = stepOf(event);
            if (!step || tooSoon(options.get('scroll-icon-delay')))
                return Clutter.EVENT_STOP;
            if (action === 'CYCLE_WINDOWS')
                bar.actions.scrollWindows(button.window ? taskbar.buttons.filter(b => b.window).map(b => b.window) : button.windows, step);
            else
                run(view, action, step);
            return Clutter.EVENT_STOP;
        }
        if (action === 'NOTHING' && !taskbar.overflows)
            return Clutter.EVENT_PROPAGATE;
    }
    if (taskbar.overflows && taskbar.contains(under)) {
        const step = stepOf(event);
        if (step)
            taskbar.scrollBy(step);
        return Clutter.EVENT_STOP;
    }
    // GNOME's own things on the bar (the system menu's volume, tray icons) keep their own scrolling.
    const ours = button || under === view.panel || taskbar.contains(under) || view.desktopButton === under ||
        [view.panel._leftBox, view.panel._centerBox, view.panel._rightBox].includes(under);
    const action = options.get('scroll-panel-action');
    if (!ours || action === 'NOTHING' || action === 'PASS_THROUGH')
        return Clutter.EVENT_PROPAGATE;
    const step = stepOf(event);
    if (step && !tooSoon(options.get('scroll-panel-delay')))
        run(view, action, step);
    return Clutter.EVENT_STOP;
}

function run(view, action, step) {
    const {bar, taskbar} = view;
    if (action === 'SWITCH_WORKSPACE')
        bar.actions.scrollWorkspace(step);
    else if (action === 'CHANGE_VOLUME')
        bar.actions.scrollVolume(-step, view.screen.index);
    else if (action === 'CYCLE_WINDOWS')
        bar.actions.scrollWindows(taskbar.buttons.flatMap(b => b.windows).filter((w, i, all) => all.indexOf(w) === i), step);
}
