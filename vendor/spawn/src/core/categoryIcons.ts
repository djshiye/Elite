// The symbolic icon of a GMenu category, picked from its id and name. No imports: unit-testable (tests/categoryIcons.test.js).
//
// Public API:
//   categoryIconFor(id, name, has?): string    `has(icon)` says whether the icon theme has it (default: yes); a glyph the
//                                              theme lacks falls back to its listed alternative. No two known categories
//                                              share an icon.

const TABLE: ReadonlyArray<readonly [RegExp, string, string?]> = [
    [/audio|video|sound|multimedia/, 'applications-multimedia-symbolic'],
    [/develop|program/, 'applications-engineering-symbolic'],
    [/edu|science/, 'applications-science-symbolic'],
    [/game/, 'applications-games-symbolic'],
    [/graphic/, 'applications-graphics-symbolic'],
    [/network|internet/, 'web-browser-symbolic'],
    [/office/, 'x-office-document-symbolic'],
    [/setting|system/, 'applications-system-symbolic'],
    // Accessories has its own glyph (Utilities keeps the wrench); a theme without it shows the Utilities one
    [/accessor/, 'applications-accessories-symbolic', 'applications-utilities-symbolic'],
    [/access|util/, 'applications-utilities-symbolic'],
];

export function categoryIconFor(id: string, name: string, has: (icon: string) => boolean = () => true): string {
    const key = `${id} ${name}`.toLowerCase();
    for (const [re, icon, fallback] of TABLE) {
        if (re.test(key))
            return has(icon) || !fallback ? icon : fallback;
    }
    return 'view-more-symbolic';
}
