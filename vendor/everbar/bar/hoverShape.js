// SPDX-License-Identifier: GPL-2.0-or-later
// How far an icon moves, by its distance from the pointer. No GNOME imports.

/**
 * o: {type, extent (icons that move, counted from the pointer), travel (share of the icon's size), zoom,
 *     rotation (degrees), convexity}
 * distance: 0 for the icon under the pointer, 1 for its neighbour; PLANK gets fractions.
 * Returns {lift, zoom, rotation}.
 */
export function hoverShape(o, distance) {
    const still = {lift: 0, zoom: 1, rotation: 0};
    const d = Math.abs(distance);
    if (o.type === 'SIMPLE')
        return d ? still : {lift: o.travel, zoom: o.zoom, rotation: o.rotation};
    const reach = Math.max(0.5, o.extent / 2 + (o.type === 'PLANK' ? 0.5 : 0));
    if (d >= reach)
        return still;
    // A bell: all of it under the pointer, nothing at the reach; convexity makes it pointed or flat.
    const strength = Math.cos(d / reach * Math.PI / 2) ** Math.max(0.1, o.convexity);
    return {
        lift: o.travel * strength,
        zoom: 1 + (o.zoom - 1) * strength,
        rotation: o.type === 'RIPPLE' ? Math.sign(distance) * o.rotation * strength : 0,
    };
}
