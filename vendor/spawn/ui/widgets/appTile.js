// AppTile: pinned-grid tile for a Shell.App (icon over a one-line name).
//
// Long names wrap onto two lines (then an ellipsis) when `multiLine` is set (`multi-lined-labels`);
// the tiles of a row then stretch to the tallest one with their content aligned to the top.
//
// Click launches (Ctrl / middle click = new window and, with keep-open-on-ctrl-click, keeps the
// menu open), right-click / Menu key / Shift+F10 opens the context menu, draggable (the layout
// wires ui/dnd.ts). Also ActionTile for custom pinned entries (commands).
//
// Public API:
//   new AppTile(app: Shell.App, host: TileHost, opts?: TileOptions)
//   tile.actor: St.Widget
//   tile.app: Shell.App
//   tile.setWidth(px)
//   tile.destroy()
//   TileHost: {launch(app, ctrl), openContext(tile, app, folderUuid?), isNew?(app), tooltips?}
//   A tile of an app the host calls new gets a "New" pill at its icon's top right corner and the accessible
//   name "<name>, new" (widgets/newBadge.ts).
//   TileOptions: {folderUuid?, iconSize?, multiLine?, name?, context?}
//   new ActionTile(name, icon, activate, host?, opts?)   same look, arbitrary action;
//                                                        opts.context = right click / Menu key
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import { nameItem } from './a11y.js';
import { makeItemButton, makeSurface, wireItem } from './interact.js';
import { makeNewBadge, newAccessibleName } from './newBadge.js';
import { makeTileLabel } from './tileLabel.js';
export const DEFAULT_TILE_ICON_SIZE = 48;
export class AppTile {
    actor;
    _app;
    constructor(app, host, opts = {}) {
        this._app = app;
        const button = makeItemButton('spawn-tile');
        this.actor = button;
        const name = opts.name ?? app.get_name() ?? '';
        const iconSize = opts.iconSize ?? DEFAULT_TILE_ICON_SIZE;
        const parts = buildTileContent(button, name, app.get_icon(), iconSize, host.tooltips, opts.multiLine);
        const isNew = Boolean(host.isNew?.(app));
        if (isNew) {
            // The icon moves into a one-cell overlay so the pill can sit on its top right corner.
            const box = parts.icon.get_parent();
            const overlay = new St.Widget({
                layout_manager: new Clutter.BinLayout(),
                x_align: Clutter.ActorAlign.CENTER,
                style: `min-width: ${iconSize + 16}px;`,
            });
            box.remove_child(parts.icon);
            parts.icon.x_align = Clutter.ActorAlign.CENTER;
            parts.icon.y_align = Clutter.ActorAlign.CENTER;
            overlay.add_child(parts.icon);
            const badge = makeNewBadge();
            badge.x_expand = true;
            badge.y_expand = true;
            badge.x_align = Clutter.ActorAlign.END;
            badge.y_align = Clutter.ActorAlign.START;
            overlay.add_child(badge);
            box.insert_child_at_index(overlay, 0);
        }
        button.accessible_name = newAccessibleName(name, isNew);
        wireItem(button, {
            activate: ctrl => host.launch(app, ctrl),
            context: () => host.openContext(button, app, opts.folderUuid),
        });
    }
    get app() {
        return this._app;
    }
    setWidth(px) {
        this.actor.set_width(px);
    }
    destroy() {
        this.actor.destroy();
    }
}
export class ActionTile {
    actor;
    constructor(name, icon, activate, host, opts = {}) {
        const button = makeItemButton('spawn-tile');
        this.actor = button;
        buildTileContent(button, name, icon, opts.iconSize ?? DEFAULT_TILE_ICON_SIZE, host?.tooltips, opts.multiLine);
        wireItem(button, { activate, context: opts.context });
    }
    setWidth(px) {
        this.actor.set_width(px);
    }
    destroy() {
        this.actor.destroy();
    }
}
/** Icon + name label inside `button`; returns both. */
export function buildTileContent(button, name, icon, iconSize, tooltips, multiLine = false) {
    button.x_expand = false;
    if (multiLine)
        button.y_expand = true;
    const box = new St.BoxLayout({
        orientation: Clutter.Orientation.VERTICAL,
        // Wrapped labels need the tile's real width: a centred box is measured at its natural width (one
        // long line), so its height is one line and the name gets an ellipsis instead of a second line.
        x_align: multiLine ? Clutter.ActorAlign.FILL : Clutter.ActorAlign.CENTER,
        x_expand: multiLine,
        y_align: multiLine ? Clutter.ActorAlign.START : Clutter.ActorAlign.CENTER,
        style_class: 'spawn-tile-box',
    });
    const iconActor = new St.Icon({
        style_class: 'spawn-tile-icon',
        icon_size: iconSize,
        x_align: Clutter.ActorAlign.CENTER,
    });
    if (typeof icon === 'string')
        iconActor.icon_name = icon;
    else if (icon)
        iconActor.gicon = icon;
    const label = makeTileLabel(name, multiLine);
    box.add_child(iconActor);
    box.add_child(label);
    const surface = makeSurface('spawn-tile-surface');
    surface.set_child(box);
    button.set_child(surface);
    nameItem(button, name, { label });
    tooltips?.attach(button, label);
    return { icon: iconActor, label };
}
