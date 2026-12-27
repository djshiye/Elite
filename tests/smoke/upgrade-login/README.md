# Upgrade, then log in

On 2026-12-21 an upgrade to Elite 0.2 took Dash to Panel, Just Perfection, Extension List and Deja
Window away, and nobody got them back: GNOME refused Elite's autostart entry, so `elite setup` never
ran. Every test passed, because they all ran `elite setup` themselves. This one does not.

    tests/smoke/upgrade-login/run.sh rpm|deb|arch <the new package>

Run it as root, from the repository root, inside a throwaway system. It installs the released Elite
0.1.6, 0.2.1, 0.9.4 and 1.0.0, then the new package, with the real module packages from their own repositories.
Seven people then log in, in GNOME's order: what `elite-takeover.service` runs, GNOME Shell, and
GNOME's own session manager, which decides by itself whether Elite's autostart entry runs.

| Person | Before |
| --- | --- |
| `own` | had the four extensions before Elite, Deja Window off, settings of their own |
| `lost` | the same with all four on, and had already lost them to 0.2.1 |
| `plain` | never had copies of their own |
| `recent` | came with 0.9.4 and logged in under it, then turned Deja Window off and changed two settings |
| `switched` | the same as `recent`, and switched to Everbar under 1.0.0, which kept a copy of the four |
| `keep` | the same as `recent` |
| `off` | the same, but turned all four off |

`recent` and `keep` still have the four, so Elite asks them first: they log in, and nothing has changed. `recent` then
says yes, which switches at once, in the running session. `keep` says no, and still has the four after another login.

Everyone else, and `recent` from then on, must end up with every module on and running and the taskbar on screen, which is Everbar's now, with
the settings they had made in the four extensions. A part of Everbar is off where they had its extension off, and for
`off` all of Everbar is. The four themselves are gone from GNOME: those of `recent` and `switched`, who said yes, are
deleted once Everbar runs, and those of `off`, who doesn't use Everbar, are still in Elite's backup folder. `own` and `lost`
still find there what Elite 0.1 took over from them, long before Everbar. It fails on 0.2.1. The Packages workflow runs it on Fedora, Ubuntu and Arch, so a
release that fails it is never drafted, signed or published.
