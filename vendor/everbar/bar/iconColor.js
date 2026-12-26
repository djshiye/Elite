// SPDX-License-Identifier: GPL-2.0-or-later
// The main colour of an app's icon, worked out once per app and icon.
import St from 'gi://St';

import {dominant} from './color.js';

const known = new Map();
const SIZE = 48;

export function iconColor(app) {
    const gicon = app.get_icon?.() ?? app.icon;
    const key = `${app.get_id()}/${gicon?.to_string?.() ?? ''}`;
    if (known.has(key))
        return known.get(key);
    let color = null;
    try {
        const theme = new St.IconTheme();
        const info = gicon && theme.lookup_by_gicon(gicon, SIZE, St.IconLookupFlags.FORCE_SIZE);
        const pixbuf = info?.load_icon();
        if (pixbuf) {
            color = dominant(pixbuf.get_pixels(), pixbuf.get_width(), pixbuf.get_height(),
                pixbuf.get_n_channels(), pixbuf.get_rowstride());
        }
    } catch (e) {
        console.debug(`Everbar: no colour for ${app.get_id()}: ${e}`);
    }
    known.set(key, color);
    return color;
}

export const forgetIconColors = () => known.clear();
