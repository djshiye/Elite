// FolderController: the pinned folder popup.
//
// Responsibility: create the FolderView (the card over both panes, on top of the panes in the layout root)
// the first time a folder opens, feed it the grid metrics, open a folder next to its tile and focus it,
// and start a rename. In the Grid layout the pinned grid first turns to the page holding the folder's tile
// (host.revealTile), so the card never anchors at a tile scrolled out of view; closing leaves the page as it is. Which view is under the popup and the switch to the 'folder' view stay with the
// layout (`host.setView`).
//
// Public API:
//   new FolderController(scope, services, state, deps)   deps: {root, tileHost, metrics, context, host}
//   folders.view: FolderView | null        null until the first folder opens
//   folders.ensure(): FolderView
//   folders.show(uuid, pointer = false)    open a folder (`pointer`: opened with a click, no app highlighted)
//   folders.rename(uuid)                   open the folder and start renaming it (context menu Rename, F2)
import { FolderView } from '../widgets/folderView.js';
export class FolderController {
    view = null;
    _scope;
    _services;
    _state;
    _root;
    _tileHost;
    _metrics;
    _context;
    _host;
    constructor(scope, services, state, deps) {
        this._scope = scope;
        this._services = services;
        this._state = state;
        this._root = deps.root;
        this._tileHost = deps.tileHost;
        this._metrics = deps.metrics;
        this._context = deps.context;
        this._host = deps.host;
    }
    ensure() {
        if (!this.view) {
            this.view = new FolderView(this._scope.child('folder view'), this._services, {
                ...this._tileHost,
                back: () => this._host.back(),
                metrics: () => ({
                    columns: this._metrics.cols,
                    tileWidth: this._metrics.tileWidth,
                    iconSize: this._metrics.tileIconSize,
                    // The popup is always a grid, so the grid's label setting applies in the list display too.
                    multiLine: this._services.settings.get('multi-lined-labels'),
                    list: this._metrics.listMode(),
                    rowIconSize: this._metrics.rowIconSize(),
                    size: this._metrics.itemSize(),
                    ...this._metrics.contentSize(),
                }),
                openMissingContext: (tile, id) => this._context.open(tile, { kind: 'custom', id }),
            });
            this._root.add_child(this.view.actor);
        }
        return this.view;
    }
    /** `pointer`: opened with a click, so no app is highlighted until the pointer or an arrow key picks one. */
    show(uuid, pointer = false) {
        const fv = this.ensure();
        // The card opens next to the folder it came from when that folder is on screen (pinned view).
        const tile = this._state.view === 'pinned' ? this._host.folderTile(uuid) : null;
        // Grid: the tile may be on another page than the one showing; the card opens next to it, so show it first.
        if (tile)
            this._host.revealTile(tile);
        // The folder vanished (deleted elsewhere, emptied): show() already went back to the default
        // view, so do not switch to an empty folder view.
        if (!fv.show(uuid, this._state.isOpen, tile?.mapped ? tile : null))
            return;
        this._host.setView('folder');
        if (!this._state.isOpen)
            return;
        if (pointer) {
            fv.focusCard();
            return;
        }
        (fv.tiles()[0] ?? fv.headerButtons()[0]).grab_key_focus();
    }
    /** Open the folder and start renaming it (its context menu's Rename, F2). */
    rename(uuid) {
        this.show(uuid);
        if (this._state.view === 'folder' && this.view?.uuid === uuid)
            this.view.startRename();
    }
}
