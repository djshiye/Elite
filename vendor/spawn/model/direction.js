// Logical <-> physical horizontal directions for right-to-left layouts (Clutter mirrors horizontal boxes).
// Pure: no gi imports, unit tested.
//
// Public API:
//   mirrorDir(dir, rtl): dir      'left' <-> 'right' when rtl; any other value unchanged
//   mirrorZone(zone, rtl): Zone   'before' <-> 'after' when rtl; 'onto' unchanged
export function mirrorDir(dir, rtl) {
    if (!rtl)
        return dir;
    return (dir === 'left' ? 'right' : dir === 'right' ? 'left' : dir);
}
export function mirrorZone(zone, rtl) {
    if (!rtl)
        return zone;
    return zone === 'before' ? 'after' : zone === 'after' ? 'before' : zone;
}
