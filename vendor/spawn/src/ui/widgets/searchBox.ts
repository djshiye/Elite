// SearchBox: the search entry (search icon, clear button, hint text).
//
// The corner radius comes from the theme module (search-entry-border-radius), not from here.
// Key handling that must happen before the text widget sees it (Down/Up/Tab to leave the entry)
// is reported through `onNavigate`; Return through `onActivate`.
//
// The two icons follow `icon-size-misc` (live).
//
// Public API:
//   new SearchBox(scope: Scope, settings: SpawnSettings)
//   box.actor: St.Entry
//   box.text: string (get/set)
//   box.onTextChanged(scope, cb: (text: string) => void)
//   box.onActivate(scope, cb: () => void)                        Return pressed
//   box.onNavigate(scope, cb: (key: number, shift: boolean, ctrl: boolean) => boolean)   Up/Down/Tab/Page Up/Down,
//                                                                 Ctrl+Return...;
//                                                                 return true when handled
//   box.focus(): void
//   box.hasFocus: boolean
//   box.insert(ch: string): void                                 insert at the cursor (type-to-search)
//   box.deleteBackward(): void
//   box.clear(): void
//   box.destroy()

import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';

import {iconSize} from '../../core/limits.js';
import type {Scope} from '../../core/scope.js';
import {searchHintKind, type SearchHintKind} from '../../core/searchHint.js';
import type {SpawnSettings} from '../../core/settings.js';

/** Hint text and accessible name for what is searched (literal _() calls so the strings can be extracted). */
function hintFor(kind: SearchHintKind): {hint: string; name: string} {
    switch (kind) {
    case 'apps-windows': return {hint: _('Search apps and windows…'), name: _('Search apps and windows')};
    case 'apps-files': return {hint: _('Search apps and files…'), name: _('Search apps and files')};
    case 'apps-windows-files': return {hint: _('Search apps, windows and files…'), name: _('Search apps, windows and files')};
    default: return {hint: _('Search apps…'), name: _('Search apps')};
    }
}

export class SearchBox {
    readonly actor: St.Entry;
    private readonly _textListeners = new Set<(text: string) => void>();
    private readonly _activateListeners = new Set<() => void>();
    private readonly _navListeners = new Set<(key: number, shift: boolean, ctrl: boolean) => boolean>();
    private _silent = false;

    constructor(scope: Scope, settings: SpawnSettings) {
        const clearIcon = new St.Icon({icon_name: 'edit-clear-symbolic', style_class: 'spawn-search-icon', accessible_name: _('Clear search')});
        const findIcon = new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'spawn-search-icon'});
        this.actor = new St.Entry({
            style_class: 'spawn-search-box',
            hint_text: hintFor('apps').hint,
            accessible_name: hintFor('apps').name,
            can_focus: true,
            track_hover: true,
            primary_icon: findIcon,
            secondary_icon: clearIcon,
            x_expand: true,
        });
        clearIcon.hide();
        // The hint follows the sources that are switched on (live).
        const sourceKeys = ['search-provider-open-windows', 'search-provider-recent-files'] as const;
        const hint = (): void => {
            const {hint: text, name} = hintFor(searchHintKind(settings.get('search-provider-open-windows'), settings.get('search-provider-recent-files')));
            this.actor.hint_text = text;
            this.actor.accessible_name = name;
        };
        hint();
        settings.onChanged(scope, sourceKeys, hint);
        // icon-size-misc: the size of both icons (<= 0 = the stylesheet's 16 px; -1 hands the size back to the CSS)
        const sizeIcons = (): void => {
            const size = iconSize(settings.get('icon-size-misc'), -1);
            findIcon.icon_size = size;
            clearIcon.icon_size = size;
        };
        sizeIcons();
        settings.onChanged(scope, ['icon-size-misc'], sizeIcons);

        const ct = this.actor.clutter_text;
        ct.connect('text-changed', () => {
            clearIcon.visible = ct.text.length > 0;
            if (this._silent)
                return;
            for (const cb of [...this._textListeners])
                cb(ct.text);
        });
        ct.connect('activate', () => {
            for (const cb of [...this._activateListeners])
                cb();
            return Clutter.EVENT_STOP;
        });
        ct.connect('key-press-event', (_a: Clutter.Actor, event: Clutter.Event) => {
            const key = event.get_key_symbol();
            const shift = Boolean(event.get_state() & Clutter.ModifierType.SHIFT_MASK);
            const ctrl = Boolean(event.get_state() & Clutter.ModifierType.CONTROL_MASK);
            for (const cb of [...this._navListeners]) {
                if (cb(key, shift, ctrl))
                    return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this.actor.connect('secondary-icon-clicked', () => {
            this.clear();
            this.focus();
        });
        scope.add(() => this.actor.destroy(), 'SearchBox');
    }

    get text(): string {
        return this.actor.get_text();
    }

    set text(value: string) {
        this.actor.set_text(value);
    }

    get hasFocus(): boolean {
        return this.actor.clutter_text.has_key_focus();
    }

    onTextChanged(scope: Scope, cb: (text: string) => void): void {
        this._textListeners.add(cb);
        scope.add(() => this._textListeners.delete(cb), 'SearchBox text listener');
    }

    onActivate(scope: Scope, cb: () => void): void {
        this._activateListeners.add(cb);
        scope.add(() => this._activateListeners.delete(cb), 'SearchBox activate listener');
    }

    onNavigate(scope: Scope, cb: (key: number, shift: boolean, ctrl: boolean) => boolean): void {
        this._navListeners.add(cb);
        scope.add(() => this._navListeners.delete(cb), 'SearchBox nav listener');
    }

    focus(): void {
        this.actor.clutter_text.grab_key_focus();
    }

    insert(ch: string): void {
        this.focus();
        const ct = this.actor.clutter_text;
        ct.insert_unichar(ch);
    }

    deleteBackward(): void {
        this.focus();
        const ct = this.actor.clutter_text;
        // delete_text counts characters, not UTF-16 units (emoji).
        const n = [...ct.text].length;
        if (n > 0)
            ct.delete_text(n - 1, n);
    }

    /** Set the text without notifying listeners. */
    setSilently(text: string): void {
        this._silent = true;
        try {
            this.actor.set_text(text);
        } finally {
            this._silent = false;
        }
    }

    clear(): void {
        this.actor.set_text('');
    }

    destroy(): void {
        this.actor.destroy();
    }
}
