// SPDX-License-Identifier: Apache-2.0
//
// Small wrappers around GNOME Shell 51's input handling (Clutter controllers
// and gestures), so the popup's widgets say what they want in one line.

import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';

/**
 * A shell Slider that leaves the mouse wheel alone, so the row around it can
 * decide whether a scroll changes the volume or scrolls a long list.
 */
export function createSlider(value) {
    const slider = new Slider(value);
    for (const action of slider.get_actions()) {
        if (action instanceof Clutter.ScrollController)
            action.enabled = false;
    }
    return slider;
}

/** A vertical St.BoxLayout. */
export function verticalBox(params = {}) {
    return new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, ...params});
}

/**
 * Calls `handler(keySymbol)` for key presses on `actor`. Return true from the
 * handler to consume the key.
 */
export function addKeyHandler(actor, handler) {
    const controller = new Clutter.KeyController();
    controller.connect('key-press', () => {
        const [, symbol] = controller.get_key();
        return handler(symbol) ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE;
    });
    actor.add_action(controller);
}

/**
 * Calls `handler(steps)` when the user scrolls over `actor`: positive steps
 * mean "more" (wheel up, or towards the end of the text direction).
 *
 * Returns a switch: `setEnabled(false)` hands the wheel back to whatever is
 * around the actor, for example a scroll view. (A scroll controller claims
 * the scroll for itself, so it has to be turned off, not just ignored.)
 */
export function addScrollHandler(actor, handler) {
    const rtl = () => actor.get_text_direction() === Clutter.TextDirection.RTL;

    const vertical = new Clutter.ScrollController({
        flags: Clutter.ScrollControllerFlags.DISCRETE |
            Clutter.ScrollControllerFlags.SCROLL_VERTICAL,
    });
    vertical.connect('scroll', (_c, _sprite, _source, _dx, dy) => handler(-dy));
    actor.add_action(vertical);

    const horizontal = new Clutter.ScrollController({
        flags: Clutter.ScrollControllerFlags.PHYSICAL_DIRECTION |
            Clutter.ScrollControllerFlags.SCROLL_HORIZONTAL,
    });
    horizontal.connect('scroll',
        (_c, _sprite, _source, dx) => handler(rtl() ? -dx : dx));
    actor.add_action(horizontal);

    return {
        setEnabled(value) {
            vertical.enabled = value;
            horizontal.enabled = value;
        },
    };
}

/**
 * Calls `handler()` on a middle-click of a panel button, without the click
 * also opening the button's menu.
 */
export function addMiddleClickHandler(panelButton, handler) {
    // The button's own gesture opens the menu on any mouse button.
    panelButton._clickGesture?.set_required_button(Clutter.BUTTON_PRIMARY);

    const gesture = new Clutter.ClickGesture();
    gesture.set_required_button(Clutter.BUTTON_MIDDLE);
    gesture.connect('recognize', () => handler());
    panelButton.add_action(gesture);
}
