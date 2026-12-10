// PanelClickThrough: a click on ANY panel button while the menu is open does what it says, in ONE click.
//
// While the popup is open, the shell's grab owns the pointer: a press outside the popup only closes it and
// is swallowed, so a click on the clock, quick settings, a tray icon, Activities or a Dash to Panel pinned app
// just closes the menu, and the user has to click again. Over a fullscreen game that second click is not even
// possible, because the panel hides again as soon as the menu closes (panel/fullscreenReveal.ts). Like the
// Windows taskbar under an open Start menu, Spawn now passes that click on: when the menu closes because of
// a press on a button in ANY panel (the top bar, Dash to Panel's panel on every monitor, not only the one the
// menu was opened from), that button gets the click, with the same mouse button (panelClickAction):
//   - an St.Button (a Dash to Panel app icon) emits `clicked` with the primary or middle button (launch / new
//     window); a right click on it opens its own context menu (Dash to Panel's `popupMenu()`), as a right
//     click on it does without Spawn in the way (an St.Button without one, like Show Apps, just gets nothing);
//   - Activities (primary) opens the Overview;
//   - a panel menu button that uses the shell's own click gesture (the clock, quick settings, the system
//     status icons, most extension indicators) toggles its menu, with any button the gesture accepts (in
//     GNOME 49+ that is any button: a right click on the clock opens the calendar too);
//   - a panel indicator with no menu that acts on its own click gesture (GNOME's screen recording and screen
//     sharing stop buttons, a PanelMenu.ButtonBox) runs that action: one click stops the recording;
//   - a touchscreen tap on any of these works like a primary click (a tray icon gets the touch event itself);
//   - a panel button that handles raw presses itself (tray icons of the AppIndicator extension: Steam, Slack,
//     Discord...; legacy tray icons) gets the press itself, replayed, so left (menu or activate), middle
//     (secondary activate) and right click (menu) do exactly what that extension does for them.
//
// Only buttons inside a known panel box are clicked, never the Spawn button the menu opened from (that click
// closes the menu, as before; a click there whose action is the button's own menu, a right click by default, opens
// that menu once the popup has closed: SpawnPopup._ownButtonClick in ui/menu.ts). The target is resolved when the menu closes, before a fullscreen panel is
// hidden again, and activated on idle, once the grab is gone. Everything is duck-typed and wrapped in
// try/catch: an API change turns this into a no-op.
//
// Public API:
//   panelClickTarget(click, anchor, deps)   the button the closing click landed on, or null
//     click: {x, y, button} of the press / release that closed the menu (null: not a pointer close)
//     anchor: the Spawn button the menu is open on (never a target)
//     deps:  {panels(): unknown[] (every panel box), actorAt(x, y), isButton(actor)}
//   panelClickAction(kind, button, canReplay)  what to do with that button: 'clicked' | 'overview' | 'toggle'
//                                          | 'recognize' | 'replay' | 'context' | null (see PanelButtonKind)
//   closingClick(kind, x, y, button)       the ClickLike a closing event stands for: a mouse press / release as is,
//                                          a touchscreen tap (touch begin / end) as a primary click
//   canReplayEvent(kind)                   the closing event can be delivered to the button again (a press or a
//                                          touch begin: tray icons read those themselves)
//   PRIMARY / MIDDLE / SECONDARY            the mouse buttons
export const PRIMARY = 1;
export const MIDDLE = 2;
export const SECONDARY = 3;
export function closingClick(kind, x, y, button) {
    return { x, y, button: kind === 'touch-begin' || kind === 'touch-end' ? PRIMARY : button };
}
export function canReplayEvent(kind) {
    return kind === 'press' || kind === 'touch-begin';
}
function contains(outer, inner) {
    try {
        return Boolean(outer?.contains?.(inner));
    }
    catch {
        return false;
    }
}
export function panelClickTarget(click, anchor, deps) {
    try {
        if (!click || !anchor || (click.button !== PRIMARY && click.button !== MIDDLE && click.button !== SECONDARY))
            return null;
        const hit = deps.actorAt(click.x, click.y);
        if (!hit || contains(anchor, hit))
            return null;
        // Any panel, not only the anchor's: the clock, quick settings and a second monitor's panel count too.
        const box = deps.panels().find(b => contains(b, hit));
        if (!box)
            return null;
        // The nearest button around the hit actor, but not above the panel box.
        for (let a = hit; a && a !== box; a = a.get_parent?.()) {
            if (contains(anchor, a))
                return null;
            if (deps.isButton(a))
                return a;
        }
        return null;
    }
    catch {
        return null;
    }
}
/**
 * What passing `button` on to a button of that kind means. `canReplay`: the closing event was a press that can
 * be delivered to the button again (a raw button needs the press; without it, primary / right toggle its menu).
 */
export function panelClickAction(kind, button, canReplay) {
    if (!kind || (button !== PRIMARY && button !== MIDDLE && button !== SECONDARY))
        return null;
    switch (kind.kind) {
        case 'launcher':
            return button === SECONDARY ? 'context' : 'clicked';
        case 'activities':
            return button === PRIMARY ? 'overview' : null;
        case 'gesture':
            return kind.gestureButton === 0 || kind.gestureButton === button ? 'toggle' : null;
        case 'action':
            return kind.gestureButton === 0 || kind.gestureButton === button ? 'recognize' : null;
        case 'raw':
            if (canReplay)
                return 'replay';
            return button === MIDDLE ? null : 'toggle';
        default:
            return null;
    }
}
