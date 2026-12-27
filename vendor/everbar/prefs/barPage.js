// SPDX-License-Identifier: GPL-2.0-or-later
// The "Bar" page: where the bar is, how big, when it hides and what's on it.
import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk';

import {readValue, resetValue, screensDiffer, valueChanged, writeValue} from './barValues.js';
import {elementsGroups} from './elements.js';
import {hidingPage} from './hidingPage.js';
import {createPreview} from './preview.js';
import {screenName} from './screens.js';
import {
    actionRow, addReset, choiceRow, comboRow, expanderRow, group, label, page, resetButton,
    sensitiveWhen, sliderRow, spinRow, subpageRow, switchRow,
} from './rows.js';
import {waitingGroup} from './waiting.js';

const EDGES = [['TOP', 'Top'], ['BOTTOM', 'Bottom'], ['LEFT', 'Left'], ['RIGHT', 'Right']];

/** A tiny screen with a bar on `edge`, for the edge buttons. */
function edgeIcon(edge) {
    const area = new Gtk.DrawingArea({content_width: 28, content_height: 20, halign: Gtk.Align.CENTER});
    area.set_draw_func((widget, cr, w, h) => {
        const c = widget.get_color();
        cr.setSourceRGBA(c.red, c.green, c.blue, 0.55);
        cr.setLineWidth(1.5);
        cr.rectangle(0.75, 0.75, w - 1.5, h - 1.5);
        cr.stroke();
        cr.setSourceRGBA(c.red, c.green, c.blue, 1);
        const thick = 5;
        const [x, y, bw, bh] = {
            TOP: [2.5, 2.5, w - 5, thick], BOTTOM: [2.5, h - thick - 2.5, w - 5, thick],
            LEFT: [2.5, 2.5, thick, h - 5], RIGHT: [w - thick - 2.5, 2.5, thick, h - 5],
        }[edge];
        cr.rectangle(x, y, bw, bh);
        cr.fill();
        cr.$dispose();
    });
    return area;
}

/** A reset button for per-screen values. */
function screenReset(ctx, row, title, whats) {
    const button = resetButton(title, () => whats.forEach(w => resetValue(ctx, w)));
    addReset(row, button);
    return (isHere = true) => {
        button.visible = isHere && whats.some(w => valueChanged(ctx, w));
    };
}

function edgeRow(ctx) {
    const row = actionRow('Screen edge');
    const toggles = new Adw.ToggleGroup({valign: Gtk.Align.CENTER});
    for (const [name, text] of EDGES) {
        const content = new Gtk.Box({
            orientation: Gtk.Orientation.VERTICAL, spacing: 4,
            margin_top: 6, margin_bottom: 6, margin_start: 6, margin_end: 6,
        });
        content.append(edgeIcon(name));
        content.append(new Gtk.Label({label: text}));
        toggles.add(new Adw.Toggle({name, child: content, tooltip: `${text} edge`}));
    }
    label(toggles, 'Screen edge');
    row.add_suffix(toggles);
    const reset = screenReset(ctx, row, 'Screen edge', ['edge']);
    let showing = false;
    toggles.connect('notify::active-name', () => {
        if (!showing && toggles.active_name)
            writeValue(ctx, 'edge', toggles.active_name);
    });
    ctx.watchScreens(['panel-position', 'panel-positions', 'primary-monitor'], () => {
        showing = true;
        toggles.active_name = readValue(ctx, 'edge');
        showing = false;
        reset();
    });
    return row;
}

function placeGroup(ctx, barPage) {
    const where = group(barPage, 'Place and size');

    const screen = choiceRow({title: 'Screen', subtitle: 'Which screen these settings are for'}, value => {
        ctx.scope = ctx.screens.find(s => s.id === value) ?? null;
        ctx.screensChanged();
    });
    where.add(screen.row);
    ctx.watchScreens(['panel-positions', 'panel-sizes', 'panel-lengths', 'panel-anchors', 'panel-position',
        'panel-size'], () => {
        screen.row.visible = ctx.screens.length > 1;
        screen.set(ctx.scope?.id ?? '',
            [['', 'All screens'], ...ctx.screens.map(s => [s.id, screenName(s, ctx.screens)])]);
        screen.row.subtitle = screensDiffer(ctx, ['edge', 'size', 'length', 'anchor'])
            ? 'Your screens differ. A change here applies to all of them.'
            : 'Which screen these settings are for';
    });

    where.add(edgeRow(ctx));

    const size = sliderRow({title: 'Thickness', min: 16, max: 128, step: 2, unit: ' px'},
        value => writeValue(ctx, 'size', value));
    where.add(size.row);
    const sizeReset = screenReset(ctx, size.row, 'Thickness', ['size']);
    ctx.watchScreens(['panel-size', 'panel-sizes', 'primary-monitor'], () => {
        size.set(readValue(ctx, 'size'));
        sizeReset();
    });

    // Length: either fit what's in it (-1) or a share of the edge.
    const fit = new Adw.SwitchRow({title: 'Fit what’s in it', subtitle: 'The bar is only as long as it needs to be'});
    where.add(fit);
    const fitReset = screenReset(ctx, fit, 'Fit what’s in it', ['length']);
    const length = sliderRow({title: 'Length', subtitle: 'Of the screen edge', min: 20, max: 100, step: 5, unit: ' %'},
        value => writeValue(ctx, 'length', value));
    where.add(length.row);
    const lengthReset = screenReset(ctx, length.row, 'Length', ['length']);
    let showing = false;
    fit.connect('notify::active', () => {
        if (!showing)
            writeValue(ctx, 'length', fit.active ? -1 : 100);
    });

    const anchor = choiceRow({title: 'Where a shorter bar sits'}, value => writeValue(ctx, 'anchor', value));
    where.add(anchor.row);
    const anchorReset = screenReset(ctx, anchor.row, 'Where a shorter bar sits', ['anchor']);

    ctx.watchScreens(['panel-lengths', 'panel-anchors', 'panel-positions', 'panel-position', 'primary-monitor'], () => {
        const percent = readValue(ctx, 'length');
        showing = true;
        fit.active = percent === -1;
        showing = false;
        // One setting, so its reset button is on the row that changed it.
        fitReset(percent === -1);
        lengthReset(percent !== -1);
        length.set(percent === -1 ? 100 : percent);
        length.row.visible = percent !== -1;
        const vertical = ['LEFT', 'RIGHT'].includes(readValue(ctx, 'edge'));
        anchor.set(readValue(ctx, 'anchor'), [
            ['START', vertical ? 'Top' : 'Left'], ['MIDDLE', 'Middle'], ['END', vertical ? 'Bottom' : 'Right'],
        ]);
        anchor.row.sensitive = percent !== 100;
        anchor.row.subtitle = percent === 100 ? 'For a bar shorter than the whole edge' : '';
        anchorReset();
    });
}

function screensGroup(ctx, barPage) {
    const screens = group(barPage, 'Several screens');
    screens.add(switchRow(ctx, 'multi-monitors', 'A bar on every screen'));

    const main = choiceRow({title: 'Main screen', subtitle: 'The screen with the main bar'},
        value => ctx.settings.set_string('primary-monitor', value));
    screens.add(main.row);
    const reset = resetButton('Main screen', () => ctx.settings.reset('primary-monitor'));
    addReset(main.row, reset);
    ctx.watchScreens(['primary-monitor'], () => {
        const stored = ctx.settings.get_string('primary-monitor');
        const known = ctx.screens.find(s => s.id === stored) ??
            (/^\d+$/.test(stored) ? ctx.screens[Number(stored)] : undefined);
        const value = known?.id ?? stored;
        const choices = [['', 'GNOME’s main screen'],
            ...ctx.screens.map(s => [s.id, screenName({...s, primary: false}, ctx.screens)])];
        if (value && !known)
            choices.push([value, 'A screen that isn’t connected']);
        main.set(value, choices);
        reset.visible = stored !== '';
        screens.visible = ctx.screens.length !== 1;
    });
}

export function barPage(ctx) {
    const result = page('Bar', 'video-display-symbolic', 'bar');
    result.add(waitingGroup(ctx, ['bar']));

    const preview = new Adw.PreferencesGroup();
    preview.add(createPreview(ctx, () => ({
        edge: readValue(ctx, 'edge'), size: readValue(ctx, 'size'),
        length: readValue(ctx, 'length'), anchor: readValue(ctx, 'anchor'), elements: readValue(ctx, 'elements'),
    })));
    result.add(preview);

    placeGroup(ctx, result);

    const hiding = group(result, 'Hiding');
    hiding.add(switchRow(ctx, 'intellihide', 'Hide the bar when it isn’t needed',
        'It comes back when you move the pointer to the edge'));
    hiding.add(sensitiveWhen(ctx,
        subpageRow(ctx, 'When and how it hides', 'Windows, the pointer, shortcut and timing', () => hidingPage(ctx)),
        ['intellihide'], s => s.get_boolean('intellihide')));

    screensGroup(ctx, result);

    const space = group(result);
    const margins = expanderRow('Margins and padding', 'Space around the bar and inside it, in pixels');
    margins.add_row(spinRow(ctx, 'panel-top-bottom-margins', 'Margin above and below'));
    margins.add_row(spinRow(ctx, 'panel-side-margins', 'Margin at both ends'));
    margins.add_row(spinRow(ctx, 'panel-top-bottom-padding', 'Padding above and below'));
    margins.add_row(spinRow(ctx, 'panel-side-padding', 'Padding at both ends'));
    space.add(margins);

    elementsGroups(ctx, result);
    return result;
}
