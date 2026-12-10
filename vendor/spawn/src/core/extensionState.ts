// What the Settings window says about the running extension (pure; no imports, usable from unit tests).
// The numbers are GNOME Shell's ExtensionState (org.gnome.Shell.Extensions GetExtensionInfo "state").
//
// Public API:
//   statusOf(state: number | null | undefined, error?: string): ExtensionStatus
//   ExtensionStatus: {kind: 'on'} | {kind: 'off'} | {kind: 'error', message: string} | {kind: 'unknown'}
//   ExtensionState                                   the shell's state numbers

export const ExtensionState = {
    ACTIVE: 1,
    INACTIVE: 2,
    ERROR: 3,
    OUT_OF_DATE: 4,
    DOWNLOADING: 5,
    INITIALIZED: 6,
    DISABLING: 7,
    ENABLING: 8,
} as const;

export type ExtensionStatus =
    | {kind: 'on'} | {kind: 'off'} | {kind: 'error'; message: string} | {kind: 'unknown'};

export function statusOf(state: number | null | undefined, error = ''): ExtensionStatus {
    switch (state) {
    case ExtensionState.ACTIVE:
    case ExtensionState.ENABLING:
        return {kind: 'on'};
    case ExtensionState.INACTIVE:
    case ExtensionState.INITIALIZED:
    case ExtensionState.DISABLING:
        return {kind: 'off'};
    case ExtensionState.ERROR:
    case ExtensionState.OUT_OF_DATE:
        return {kind: 'error', message: error.trim() !== '' ? error.trim() : state === ExtensionState.OUT_OF_DATE ? 'It does not support this version of GNOME Shell.' : ''};
    default:
        return {kind: 'unknown'};
    }
}
