// A readable name for an app id whose .desktop file is not installed (the "not installed" tiles, rows and
// context menus in the menu, and the pinned lists in Settings). No imports: usable from unit tests under gjs -m.
//
// Public API:
//   friendlyAppName(id): string   'com.spotify.Client' -> 'Spotify', 'org.signal.Signal' -> 'Signal',
//                                 'firefox.desktop' -> 'Firefox', 'visual-studio-code.desktop' -> 'Visual Studio Code'

/** Last segments of a Flatpak / D-Bus style id that say nothing about the app ('com.spotify.Client'). */
const GENERIC = new Set(['client', 'app', 'application', 'desktop', 'gui', 'stable', 'main', 'linux', 'qt', 'gtk']);

function titleCase(text: string): string {
    return text
        .replace(/[-_]+/g, ' ')
        .trim()
        .split(/\s+/)
        .filter(Boolean)
        .map(word => (word === word.toLowerCase() ? word.charAt(0).toUpperCase() + word.slice(1) : word))
        .join(' ');
}

export function friendlyAppName(id: string): string {
    const bare = id.replace(/\.desktop$/, '');
    const parts = bare.split('.').filter(p => p !== '');
    let chosen: string;
    if (parts.length >= 3) {
        // reverse-DNS: never the leading 'com' / 'org'; skip generic tails and short lowercase abbreviations
        // ('com.heroicgameslauncher.hgl' -> 'Heroicgameslauncher') when a longer name precedes them.
        const names = parts.slice(1);
        let i = names.length - 1;
        while (i > 0 && GENERIC.has(names[i]!.toLowerCase()))
            i--;
        if (i > 0 && names[i]!.length <= 3 && names[i] === names[i]!.toLowerCase())
            i--;
        chosen = names[i]!;
    } else {
        chosen = parts.length > 0 ? parts.join('.') : bare;
    }
    // 'firefox_firefox' (snap id): the same word twice is one word
    const halves = chosen.split('_');
    if (halves.length === 2 && halves[0]!.toLowerCase() === halves[1]!.toLowerCase())
        chosen = halves[0]!;
    return titleCase(chosen) || id;
}
