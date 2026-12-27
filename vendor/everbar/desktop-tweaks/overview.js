// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME's overview: its dock, search, workspaces and window pictures.
import St from 'gi://St';
import {Dash} from 'resource:///org/gnome/shell/ui/dash.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {ControlsState} from 'resource:///org/gnome/shell/ui/overviewControls.js';
import {ListSearchResults} from 'resource:///org/gnome/shell/ui/search.js';
import {WindowPreview} from 'resource:///org/gnome/shell/ui/windowPreview.js';
import {WorkspaceBackground} from 'resource:///org/gnome/shell/ui/workspace.js';
import {ThumbnailState, ThumbnailsBox, WorkspaceThumbnail} from 'resource:///org/gnome/shell/ui/workspaceThumbnail.js';
import {FitMode, WorkspacesView} from 'resource:///org/gnome/shell/ui/workspacesView.js';

const controls = () => Main.overview._overview.controls;
const relayout = () => controls().layout_manager.layout_changed();

function setDashSize(tweak) {
    const size = tweak.number('dash-icon-size');
    if (!size)
        return;
    const {dash} = Main.overview;
    // GNOME works out the size from the number of apps.
    tweak.add(() => dash._adjustIconSize());
    tweak.replace(Dash.prototype, '_adjustIconSize', () => function () {
        const items = [...this._box.get_children().filter(item => !item.animatingOut), this._showAppsIcon];
        if (this.iconSize !== size) {
            this.iconSize = size;
            this.emit('icon-size-changed');
        }
        items.forEach(item => item.child?._delegate?.icon?.setIconSize(size));
        this._separator?.set_height(size);
    });
    dash._adjustIconSize();
}

function stopTyping(tweak) {
    if (tweak.isOn('type-to-search'))
        return;
    const text = controls().searchController._text;
    const listen = on => Main.overview.visible && text.set_input_interceptor(on ? global.stage : null);
    tweak.connect(Main.overview, 'showing', () => text.set_input_interceptor(null));
    tweak.add(() => listen(true));
    listen(false);
}

function showThumbnails(tweak) {
    const isShown = tweak.isOn('workspace');
    if (isShown && !tweak.isOn('workspace-switcher-should-show'))
        return;
    const box = controls()._thumbnailsBox;
    tweak.add(() => box._updateShouldShow());
    tweak.replace(ThumbnailsBox.prototype, '_updateShouldShow', () => function () {
        if (this._shouldShow === isShown)
            return;
        this._shouldShow = isShown;
        this.notify('should-show');
    });
    box._updateShouldShow();
}

function setThumbnailSize(tweak) {
    const percent = tweak.number('workspace-switcher-size');
    if (!percent)
        return;
    const box = controls()._thumbnailsBox;
    tweak.add(() => box.queue_relayout());
    tweak.set(box, '_maxThumbnailScale', percent / 100);
    // The ones on the other screens are made anew each time.
    tweak.replace(ThumbnailsBox.prototype, '_init', original => function (...args) {
        original.apply(this, args);
        this._maxThumbnailScale = percent / 100;
    });
    box.queue_relayout();
}

function setSpacing(tweak) {
    const own = tweak.number('controls-manager-spacing-size');
    const inAppGrid = tweak.isOn('workspaces-in-app-grid');
    if (!own && inAppGrid)
        return;
    const layout = Object.getPrototypeOf(controls().layout_manager);
    tweak.add(relayout);
    tweak.replace(layout, '_computeWorkspacesBoxForState', original =>
        function (state, box, search, dash, thumbnails, spacing) {
            const result = original.call(this, state, box, search, dash, thumbnails, own || spacing);
            if (state === ControlsState.APP_GRID && !inAppGrid)
                result.set_size(result.get_width(), 0);
            return result;
        });
    tweak.replace(layout, '_getAppDisplayBoxForState', original =>
        function (state, box, search, dash, workspaces, spacing) {
            const result = original.call(this, state, box, search, dash, workspaces, own || spacing);
            // No gap above and below workspaces that aren't there.
            if (state === ControlsState.APP_GRID && !inAppGrid)
                result.y1 -= own || spacing;
            return result;
        });
    relayout();
}

function setCorners(tweak) {
    const size = tweak.number('workspace-background-corner-size');
    if (!size)
        return;
    tweak.replace(WorkspaceBackground.prototype, '_updateBorderRadius', () => function () {
        const {scaleFactor} = St.ThemeContext.get_for_stage(global.stage);
        const {content} = this._bgManager.backgroundActor;
        content.rounded_clip_radius = (size - 1) * scaleFactor * Math.min(1, this._stateAdjustment.value);
    });
}

function hideNeighbours(tweak) {
    if (tweak.isOn('workspace-peek'))
        return;
    tweak.replace(WorkspacesView.prototype, '_getSpacing', original => function (box, fitMode, vertical) {
        const spacing = original.call(this, box, fitMode, vertical);
        return fitMode === FitMode.SINGLE ? Math.max(spacing, vertical ? box.get_height() : box.get_width()) : spacing;
    });
}

function openFromThumbnail(tweak) {
    if (!tweak.isOn('workspace-thumbnail-to-main-view'))
        return;
    tweak.replace(WorkspaceThumbnail.prototype, 'activate', original => function (time) {
        const button = Main.overview.dash.showAppsButton;
        if (this.state > ThumbnailState.NORMAL || !button.checked) {
            original.call(this, time);
            return;
        }
        button.checked = false;
        if (!this.metaWorkspace.active)
            this.metaWorkspace.activate(time);
    });
}

export const overview = [
    {keys: ['dash'], apply: tweak => tweak.isOn('dash') || tweak.hide(Main.overview.dash)},
    {keys: ['dash-icon-size'], apply: setDashSize},
    {keys: ['dash-separator'], apply: tweak => tweak.isOn('dash-separator') || tweak.look('everbar-no-dash-separator')},
    {keys: ['dash-app-running'], apply: tweak => tweak.isOn('dash-app-running') || tweak.look('everbar-no-dash-dots')},
    {keys: ['show-apps-button'], apply: tweak => tweak.isOn('show-apps-button') || tweak.hide(Main.overview.dash._showAppsIcon)},
    {keys: ['search'], apply: tweak => tweak.isOn('search') || tweak.hide(controls()._searchEntryBin)},
    {keys: ['type-to-search'], apply: stopTyping},
    {
        keys: ['max-displayed-search-results'],
        apply: tweak => {
            const max = tweak.number('max-displayed-search-results');
            if (max)
                tweak.replace(ListSearchResults.prototype, '_getMaxDisplayedResults', () => () => max);
        },
    },
    {keys: ['workspace', 'workspace-switcher-should-show'], apply: showThumbnails},
    {keys: ['workspace-switcher-size'], apply: setThumbnailSize},
    {keys: ['workspaces-in-app-grid', 'controls-manager-spacing-size'], apply: setSpacing},
    {keys: ['workspace-background-corner-size'], apply: setCorners},
    {keys: ['workspace-peek'], apply: hideNeighbours},
    {keys: ['workspace-thumbnail-to-main-view'], apply: openFromThumbnail},
    {
        keys: ['window-picker-icon'],
        apply: tweak => tweak.isOn('window-picker-icon') ||
            tweak.replace(WindowPreview.prototype, '_init', original => function (...args) {
                original.apply(this, args);
                this._icon.hide();
            }),
    },
    {
        keys: ['window-preview-caption'],
        apply: tweak => tweak.isOn('window-preview-caption') ||
            tweak.replace(WindowPreview.prototype, 'showOverlay', original => function (animate) {
                original.call(this, animate);
                this._title.hide();
            }),
    },
    {
        keys: ['window-preview-close-button'],
        apply: tweak => tweak.isOn('window-preview-close-button') ||
            tweak.replace(WindowPreview.prototype, 'showOverlay', original => function (animate) {
                original.call(this, animate);
                this._closeButton.hide();
            }),
    },
];
