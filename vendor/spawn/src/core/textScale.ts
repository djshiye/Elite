// What the menu does with a large text-scaling-factor (GNOME Settings > Accessibility > Large Text, 1.25 / 1.5 / 2.0).
// No imports: unit-testable (tests/textScale.test.js).
//
// Public API:
//   LARGE_TEXT_FACTOR = 1.25       from here on the menu tags itself "spawn-large-text" and grows its panes
//   isLargeText(factor): boolean
//   textGrow(factor): number       1 up to 1.24; then half of the extra scale (1.5 -> 1.25, 2 -> 1.5, capped at 2.0 -> 1.5):
//                                  what the right pane's width and the grid's tile width are multiplied by, so names fit
//                                  without the popup growing as fast as the font

export const LARGE_TEXT_FACTOR = 1.25;

export function isLargeText(factor: number): boolean {
    return Number.isFinite(factor) && factor >= LARGE_TEXT_FACTOR;
}

export function textGrow(factor: number): number {
    if (!isLargeText(factor))
        return 1;
    return 1 + (Math.min(factor, 2) - 1) * 0.5;
}
