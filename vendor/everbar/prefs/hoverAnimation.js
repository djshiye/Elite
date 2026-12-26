// SPDX-License-Identifier: GPL-2.0-or-later
// The settings of the hover movement. Each is a dictionary with one number per movement type;
// only the number of the type that is picked is shown and changed.
import GLib from 'gi://GLib';

import {addReset, comboRow, numberRow, resetButton} from './rows.js';

const TYPES = [['SIMPLE', 'Simple lift'], ['RIPPLE', 'Ripple'], ['PLANK', 'Magnify']];
const PREFIX = 'animate-appicon-hover-animation-';
const FIELDS = [
    {key: `${PREFIX}duration`, title: 'How long it takes', subtitle: 'In milliseconds', min: 0, max: 1000, step: 10},
    {key: `${PREFIX}zoom`, title: 'Size', subtitle: 'Percent of the normal size', min: 50, max: 300, step: 5, factor: 100},
    {key: `${PREFIX}travel`, title: 'Lift', subtitle: 'Percent of the icon’s size', min: -100, max: 100, step: 5, factor: 100},
    {key: `${PREFIX}rotation`, title: 'Turn', subtitle: 'In degrees', min: -360, max: 360, step: 5},
    {key: `${PREFIX}extent`, title: 'Icons that move', subtitle: 'How far the effect spreads',
        min: 1, max: 20, step: 1, neighbours: true},
    {key: `${PREFIX}convexity`, title: 'How sharply it fades', subtitle: 'Higher keeps it closer to the pointer',
        min: 0, max: 10, step: 0.1, digits: 1, neighbours: true},
];

export function hoverAnimationRows(ctx, expander) {
    const {settings} = ctx;
    const typeKey = `${PREFIX}type`;
    expander.add_row(comboRow(ctx, typeKey, 'How it moves', TYPES));

    for (const field of FIELDS) {
        const factor = field.factor ?? 1;
        const signature = settings.settings_schema.get_key(field.key).get_value_type().dup_string();
        const type = () => settings.get_string(typeKey);
        const dictionary = () => settings.get_value(field.key).deepUnpack();
        const byDefault = () => settings.get_default_value(field.key).deepUnpack()[type()];
        const write = stored => {
            const next = dictionary();
            if (stored === undefined)
                delete next[type()];
            else
                next[type()] = signature === 'a{sd}' ? stored : Math.round(stored);
            settings.set_value(field.key, new GLib.Variant(signature, next));
        };

        const {row, set} = numberRow(field, shown => write(Math.round(shown / factor * 100) / 100));
        const reset = resetButton(field.title, () => write(byDefault()));
        addReset(row, reset);
        ctx.watch([field.key, typeKey], () => {
            const stored = dictionary()[type()];
            const fallback = field.key.endsWith('zoom') ? 1 : field.key.endsWith('extent') ? 1 : 0;
            set(Math.round((stored ?? byDefault() ?? fallback) * factor * 10) / 10);
            row.visible = !field.neighbours || type() !== 'SIMPLE';
            reset.visible = stored !== byDefault();
        });
        expander.add_row(row);
    }
}
