// Shared types of the menu layout modules (ui/layout.ts and ui/layout/*).
//
// Responsibility: the vocabulary the layout's controllers share, kept free of any widget so each module
// can depend on it without depending on the others.
//
// Public API:
//   LayoutHost      what the layout may ask of the popup (re-exported by ui/layout.ts)
//   ViewId          the views the left pane can show ('folder' is the popup over another view)
//   LayoutState     the few facts every controller reads (current view, open, destroyed, anchor side...);
//                   only the coordinator (SpawnLayout) writes them
//   Group           one keyboard group: a list or grid of focusable items with `cols` columns (or its own `move`)
//   Dir             an arrow direction
//   TileEntry       a cached pinned tile with the scope that owns its drag / drop wiring
import St from 'gi://St';
/** What every controller may read about the layout; SpawnLayout is the only writer. */
export class LayoutState {
    view = 'pinned';
    /** The view under an open folder popup (where closing the popup returns to). */
    underFolder = 'pinned';
    isOpen = false;
    destroyed = false;
    side = St.Side.TOP;
    anchor = null;
    /** Where the search entry currently sits (resolved from `search-entry-location`, "Auto" included). */
    searchTop = false;
}
