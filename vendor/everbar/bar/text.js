// SPDX-License-Identifier: GPL-2.0-or-later
// Titles as the bar and the previews write them. No GNOME imports.

/** A window's title as one line. */
export const oneLine = title => (title ?? '').replace(/\s+/g, ' ').trim();

/** A size in the settings' px. In points, because those follow the text size a person set in GNOME; 4 px are 3 pt. */
export const fontSize = px => `font-size: ${px * 0.75}pt`;
