// RELEASE replacement for src/core/flavour.ts (see there). Copied over the real file by tools/build.sh --release.
export const DEV_BUILD = false;
export const DEV_ONLY_KEYS = [];
export function isDevMode(_settings) {
    return false;
}
