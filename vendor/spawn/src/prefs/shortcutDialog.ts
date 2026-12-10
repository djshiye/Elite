// Shortcut-capture dialog for the custom menu hotkey.
//
// Public API:
//   captureShortcut(parent, current, conflict?): Promise<string | null | undefined>
//     resolves to the accelerator string ('<Super>space'), '' to clear it, or undefined if
//     the user cancelled. (null is never returned; the union keeps callers explicit.)
//     A global shortcut needs Ctrl, Alt or Super (Shift alone would steal normal typing), except
//     for the F1-F12 and Menu keys. `conflict(accel)` may return a warning shown under the keys (the button
//     then reads "Set Anyway"). Enter confirms a captured combination; Tab moves focus.
//   keycap(text): Gtk.Label                              one keycap (shared with the About page's key list)
//   accelLabel(accel): string, shortcutKeys(accel): Gtk.Box, setShortcutKeys(box, accel)   keycaps showing "Space" as a word
//   keyAction(keyval, mask, pending, otherButtonFocused): KeyAction
//     the pure key decision, exported for tests.

import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk?version=4.0';
import Gtk from 'gi://Gtk?version=4.0';

const GLOBAL_MODS = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK;

function isAllowed(keyval: number, mask: number): boolean {
    if (keyval >= Gdk.KEY_F1 && keyval <= Gdk.KEY_F12 || keyval === Gdk.KEY_Menu)
        return true;
    return (mask & GLOBAL_MODS) !== 0;
}

// Keycaps drawn from the text colour, so they match Gtk.ShortcutLabel's in light and dark and show words ("Space", "Page Up").
const KEYCAP_CSS = `label.spawn-keycap {
    min-height: 18px; padding: 2px 8px; border-radius: 6px; font-size: 0.85em;
    background-color: alpha(currentColor, 0.1); box-shadow: 0 1px alpha(currentColor, 0.2);
}`;
let keycapCss: Gtk.CssProvider | null = null;

/** One keycap for a key named in words; installs the keycap style on first use. */
export function keycap(text: string): Gtk.Label {
    if (!keycapCss) {
        keycapCss = new Gtk.CssProvider();
        keycapCss.load_from_string(KEYCAP_CSS);
        const display = Gdk.Display.get_default();
        if (display)
            Gtk.StyleContext.add_provider_for_display(display, keycapCss, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);
    }
    return new Gtk.Label({label: text, css_classes: ['spawn-keycap']});
}

/** Human label of an accelerator ("Super+Space"), the raw string when it cannot be parsed. */
export function accelLabel(accel: string): string {
    const [ok, keyval, mods] = Gtk.accelerator_parse(accel);
    return ok && mods !== null ? Gtk.accelerator_get_label(keyval, mods) : accel;
}

/**
 * The keys of an accelerator as keycaps with words ("Super" + "Space"). Gtk.ShortcutLabel draws the space bar as a
 * small "␣" glyph that nobody recognises; this shows the word.
 */
export function shortcutKeys(accel: string, disabledText = 'No shortcut'): Gtk.Box {
    const box = new Gtk.Box({orientation: Gtk.Orientation.HORIZONTAL, spacing: 6, valign: Gtk.Align.CENTER, halign: Gtk.Align.CENTER});
    setShortcutKeys(box, accel, disabledText);
    return box;
}

/** Replaces the keycaps of a box made by shortcutKeys(). */
export function setShortcutKeys(box: Gtk.Box, accel: string, disabledText = 'No shortcut'): void {
    for (let child = box.get_first_child(); child; child = box.get_first_child())
        box.remove(child);
    const [ok, keyval] = Gtk.accelerator_parse(accel);
    if (!ok || keyval === 0) {
        box.append(new Gtk.Label({label: disabledText, css_classes: ['dim-label']}));
        box.update_property([Gtk.AccessibleProperty.LABEL], [disabledText]);
        return;
    }
    const text = accelLabel(accel);
    // "Ctrl++" is Ctrl and the plus key
    const parts = text.endsWith('++') ? [...text.slice(0, -2).split('+'), '+'] : text.split('+');
    parts.forEach((part, i) => {
        if (i > 0)
            box.append(new Gtk.Label({label: '+', css_classes: ['dim-label']}));
        box.append(keycap(part));
    });
    box.update_property([Gtk.AccessibleProperty.LABEL], [text]);
}

export type KeyAction =
    | {kind: 'cancel'} | {kind: 'clear'} | {kind: 'confirm'} | {kind: 'pass'}
    | {kind: 'ignore'} | {kind: 'warn'} | {kind: 'capture', accel: string};

const TAB_KEYS = [Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_KP_Tab];
const CONFIRM_KEYS = [Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter, Gdk.KEY_space, Gdk.KEY_KP_Space];

/** What a key press in the capture dialog does. `mask` is already reduced with accelerator_get_default_mod_mask().
 *  `pending`: a combination has been captured. `otherButtonFocused`: focus is on a button other than "Set Shortcut"
 *  (e.g. the header bar's close button), whose own Return / Space activation must win. */
export function keyAction(keyval: number, mask: number, pending: boolean, otherButtonFocused: boolean): KeyAction {
    if (keyval === Gdk.KEY_Escape && mask === 0)
        return {kind: 'cancel'};
    if (keyval === Gdk.KEY_BackSpace && mask === 0)
        return {kind: 'clear'};
    // Tab can never be a shortcut (accelerator_valid rejects it); let GTK move the focus.
    if (TAB_KEYS.includes(keyval))
        return {kind: 'pass'};
    if (CONFIRM_KEYS.includes(keyval) && mask === 0) {
        if (otherButtonFocused)
            return {kind: 'pass'};
        return pending ? {kind: 'confirm'} : {kind: 'warn'};
    }
    const lower = Gdk.keyval_to_lower(keyval);
    // Modifier-only keys are invalid; an unmodified key is only accepted when isAllowed() (F1-F12, Menu).
    if (!Gtk.accelerator_valid(lower, mask))
        return {kind: 'ignore'};
    if (!isAllowed(lower, mask))
        return {kind: 'warn'};
    return {kind: 'capture', accel: Gtk.accelerator_name(lower, mask)};
}

/** `conflict(accel)`: text for a warning when the combination is already used elsewhere (the caller decides what counts). */
export function captureShortcut(parent: Gtk.Widget, current: string, conflict?: (accel: string) => string | null): Promise<string | null | undefined> {
    return new Promise(resolve => {
        let result: string | undefined;
        let pending: string | null = null;

        const dialog = new Adw.Dialog({title: 'Set Shortcut', content_width: 400, can_close: true});
        const toolbar = new Adw.ToolbarView();
        toolbar.add_top_bar(new Adw.HeaderBar());

        const box = new Gtk.Box({
            orientation: Gtk.Orientation.VERTICAL,
            spacing: 18,
            margin_top: 24,
            margin_bottom: 24,
            margin_start: 24,
            margin_end: 24,
        });
        const hint = new Gtk.Label({
            label: 'Press the key combination you want to use, then Enter to set it.\nEsc cancels, Backspace clears the shortcut.',
            justify: Gtk.Justification.CENTER,
            wrap: true,
        });
        const warning = new Gtk.Label({
            label: 'Use Ctrl, Alt or Super with the key, so the shortcut does not interfere with typing.',
            css_classes: ['dim-label', 'caption'],
            justify: Gtk.Justification.CENTER,
            wrap: true,
            visible: false,
        });
        const shown = shortcutKeys(current);
        const clash = new Gtk.Label({
            css_classes: ['warning', 'caption'],
            justify: Gtk.Justification.CENTER,
            wrap: true,
            visible: false,
        });
        // A shortcut that is already set may clash with GNOME too: say so when the dialog opens.
        const existing = current !== '' ? conflict?.(current) ?? null : null;
        if (existing !== null) {
            clash.set_label(existing.replace(/ Set it anyway\?$/, ''));
            clash.set_visible(true);
        }
        const apply = new Gtk.Button({label: 'Set Shortcut', halign: Gtk.Align.CENTER, sensitive: false, css_classes: ['suggested-action', 'pill']});
        box.append(hint);
        box.append(warning);
        box.append(shown);
        box.append(clash);
        box.append(apply);
        toolbar.set_content(box);
        dialog.set_child(toolbar);

        const confirm = () => {
            result = pending ?? undefined;
            dialog.close();
        };

        const keys = new Gtk.EventControllerKey({propagation_phase: Gtk.PropagationPhase.CAPTURE});
        keys.connect('key-pressed', (_c: Gtk.EventControllerKey, keyval: number, _keycode: number, state: Gdk.ModifierType) => {
            const mask = state & Gtk.accelerator_get_default_mod_mask();
            const focus = (dialog.get_root() as Gtk.Window | null)?.get_focus() ?? null;
            const btn = focus instanceof Gtk.Button ? focus : focus?.get_ancestor(Gtk.Button.$gtype) ?? null;
            const action = keyAction(keyval, mask, pending !== null, btn !== null && btn !== apply);
            switch (action.kind) {
            case 'cancel':
                dialog.close();
                return true;
            case 'clear':
                result = '';
                dialog.close();
                return true;
            case 'confirm':
                confirm();
                return true;
            case 'pass':
                return false;
            case 'ignore':
                return true;
            case 'warn':
                warning.set_visible(true);
                return true;
            case 'capture':
                warning.set_visible(false);
                pending = action.accel;
                {
                    const text = conflict?.(pending) ?? null;
                    clash.set_label(text ?? '');
                    clash.set_visible(text !== null);
                    apply.set_label(text !== null ? 'Set Anyway' : 'Set Shortcut');
                }
                setShortcutKeys(shown, pending);
                apply.set_sensitive(true);
                // So a screen reader announces the button and Enter / Space on it is the obvious next step.
                apply.grab_focus();
                return true;
            }
        });
        dialog.add_controller(keys);

        apply.connect('clicked', confirm);
        dialog.connect('closed', () => resolve(result));
        dialog.present(parent);
    });
}
