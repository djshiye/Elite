// The pinned apps of a brand-new profile, picked from what is installed (pure: the probe is injected).
//
// The schema default pins Firefox, Files, Software, Settings and Ptyxis, which is wrong on a computer without
// some of them and repeats Software and Settings, which the right-pane shortcuts already list. A fresh profile
// instead gets the default browser, Files, a text editor, Calendar and the terminal, whichever of them exist.
//
// Public API:
//   AppProbe: {has(desktopId): boolean, defaultBrowser(): string | null}
//   freshPins(probe): string[]        desktop ids, in menu order, only installed ones, no repeats

export interface AppProbe {
    has(desktopId: string): boolean;
    /** The desktop id GNOME opens https links with, when it knows one. */
    defaultBrowser(): string | null;
}

const BROWSERS = ['firefox.desktop', 'org.mozilla.firefox.desktop', 'firefox_firefox.desktop', 'firefox-esr.desktop', 'org.gnome.Epiphany.desktop'];
const FILES = ['org.gnome.Nautilus.desktop'];
const EDITORS = ['org.gnome.TextEditor.desktop', 'org.gnome.gedit.desktop', 'gedit.desktop'];
const CALENDAR = ['org.gnome.Calendar.desktop'];
const TERMINALS = ['org.gnome.Ptyxis.desktop', 'org.gnome.Console.desktop', 'org.gnome.Terminal.desktop'];

export function freshPins(probe: AppProbe): string[] {
    const out: string[] = [];
    const take = (candidates: readonly string[]): void => {
        const found = candidates.find(id => id !== '' && probe.has(id));
        if (found && !out.includes(found))
            out.push(found);
    };
    const browser = probe.defaultBrowser();
    take(browser && browser !== '' ? [browser, ...BROWSERS] : BROWSERS);
    take(FILES);
    take(EDITORS);
    take(CALENDAR);
    take(TERMINALS);
    return out;
}
