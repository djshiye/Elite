// Whether the menu can still be opened by the user at all (pure; used by the Settings warning row).
//
// Public API:
//   menuUnreachable(appearance, superKey, hotkeys): boolean
//     true when the panel button is hidden (appearance 'None'), the Super key does not open the menu and
//     there is no custom shortcut: nothing is left to open it with.

export function menuUnreachable(appearance: string, superKey: boolean, hotkeys: readonly string[]): boolean {
    return appearance === 'None' && !superKey && hotkeys.every(k => k.trim() === '');
}
