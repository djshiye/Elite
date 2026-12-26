// SPDX-License-Identifier: GPL-2.0-or-later
// Other extensions put things into our actors: Everglass a pane of glass under the window previews and its gliding
// highlight under the apps. A guest gets the size it asks for, at the place it was given, and never moves ours.

/** allocate() for an actor whose own child fills `box`; everything else in it is a guest. */
export function allocateWithGuests(actor, own, box) {
    own.allocate(box);
    for (const child of actor.get_children()) {
        if (child !== own)
            child.allocate_preferred_size(child.fixed_x, child.fixed_y);
    }
}
