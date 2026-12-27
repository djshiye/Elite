// SPDX-License-Identifier: GPL-2.0-or-later
// The numbers on the bar, and a menu with a small graph of the last minutes for each.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {ownIcon} from '../shared/icons.js';
import {Scope} from '../shared/scope.js';
import {degrees, memorySize, percent, rate, shortRate} from './numbers.js';

const KEEP = 60;            // readings in a graph
const WARM = 90;            // degrees Celsius
const FULL = 0.92;
const APPS = ['org.gnome.SystemMonitor.desktop', 'io.missioncenter.MissionCenter.desktop', 'net.nokyan.Resources.desktop'];

// What can be shown: its setting, icon and name, the text on the bar and in the menu, how far up the graph it is
// (from 0 to 1, or null), and whether it is a reason to look.
const PARTS = [
    {
        key: 'show-processor', icon: 'processor', title: 'Processor',
        text: n => percent(n.processor), more: n => percent(n.processor), level: n => n.processor,
    }, {
        key: 'show-memory', icon: 'memory', title: 'Memory',
        text: n => percent(n.memory?.share ?? null),
        more: n => n.memory ? `${memorySize(n.memory.used)} of ${memorySize(n.memory.total)} GiB` : '–',
        level: n => n.memory?.share ?? null, isHigh: n => (n.memory?.share ?? 0) >= FULL,
    }, {
        key: 'show-temperature', icon: 'temperature', title: 'Temperature',
        text: (n, f) => degrees(n.temperature, f),
        more: (n, f) => n.temperature === null ? 'No sensor found' : `${degrees(n.temperature, f)}${f ? 'F' : 'C'}`,
        level: n => n.temperature === null ? null : Math.min(1, Math.max(0, n.temperature / 100)),
        isHigh: n => (n.temperature ?? 0) >= WARM, isMissing: n => n.temperature === null,
    }, {
        key: 'show-network', icon: 'network', title: 'Network', isWide: true,
        text: n => n.network ? rate(n.network.down + n.network.up) : '–',
        short: n => n.network ? shortRate(n.network.down + n.network.up) : '–',
        more: n => n.network ? `↓ ${rate(n.network.down)}   ↑ ${rate(n.network.up)}` : '–',
        amount: n => n.network ? n.network.down + n.network.up : null,
    },
];

/** A line for the last readings, with the newest at the right. */
const Graph = GObject.registerClass(class EverbarGraph extends St.DrawingArea {
    _init() {
        super._init({style_class: 'everbar-graph', x_expand: true});
        this._levels = [];
    }

    set levels(levels) {
        this._levels = levels;
        this.queue_repaint();
    }

    vfunc_repaint() {
        const cr = this.get_context();
        const [width, height] = this.get_surface_size();
        const {red, green, blue} = this.get_theme_node().get_foreground_color();
        const isBackwards = this.get_text_direction() === Clutter.TextDirection.RTL;
        const at = i => {
            const x = width - (this._levels.length - 1 - i) * width / (KEEP - 1);
            return [isBackwards ? width - x : x, 1 + (1 - this._levels[i]) * (height - 2)];
        };
        if (this._levels.length > 1) {
            this._levels.forEach((_level, i) => cr.lineTo(...at(i)));
            cr.setLineWidth(1.5 * St.ThemeContext.get_for_stage(global.stage).scale_factor);
            cr.setSourceRGBA(red / 255, green / 255, blue / 255, 1);
            cr.strokePreserve();
            cr.lineTo(at(this._levels.length - 1)[0], height);
            cr.lineTo(at(0)[0], height);
            cr.closePath();
            cr.setSourceRGBA(red / 255, green / 255, blue / 255, 0.18);
            cr.fill();
        }
        cr.$dispose();
    }
});

export const MonitorButton = GObject.registerClass(class EverbarMonitorButton extends PanelMenu.Button {
    _init(settings, openPreferences) {
        super._init(0.5, 'System monitor');
        this._settings = settings;
        this._scope = new Scope();
        this._numbers = null;
        this._history = new Map(PARTS.map(part => [part, []]));

        this._box = new St.BoxLayout({style_class: 'everbar-monitor', y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.CENTER});
        this.add_child(this._box);
        this.menu.actor.add_style_class_name('everbar-monitor-menu');
        this._parts = PARTS.map(part => this._makePart(part));
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const app = APPS.map(id => Shell.AppSystem.get_default().lookup_app(id)).find(found => found);
        if (app)
            this.menu.addAction(`Open ${app.get_name()}`, () => app.activate());
        this.menu.addAction('Settings', () => openPreferences());

        this.menu.connect('open-state-changed', (_m, isOpen) => isOpen && this._write());
        this._scope.settings(settings, [...PARTS.map(p => p.key), 'fahrenheit'], () => this._write());
        this._scope.connect(Main.panel, 'notify::style-class', () => this._turn());
        this.connect('destroy', () => this._scope.dispose());
        this._turn();
        this._write();
    }

    _makePart(part) {
        const chip = new St.BoxLayout({style_class: 'everbar-monitor-part'});
        chip.add_child(new St.Icon({gicon: ownIcon(part.icon), style_class: 'system-status-icon'}));
        const text = new St.Label({y_align: Clutter.ActorAlign.CENTER, x_align: Clutter.ActorAlign.CENTER});
        text.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        chip.add_child(text);
        if (part.isWide)
            chip.add_style_class_name('wide');
        this._box.add_child(chip);

        const row = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false, style_class: 'everbar-monitor-row'});
        const column = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true, style_class: 'everbar-monitor-column'});
        const line = new St.BoxLayout();
        line.add_child(new St.Label({text: part.title, x_expand: true}));
        const more = new St.Label({style_class: 'everbar-monitor-value'});
        line.add_child(more);
        const graph = new Graph();
        column.add_child(line);
        column.add_child(graph);
        row.add_child(column);
        this.menu.addMenuItem(row);
        return {part, chip, text, row, more, graph};
    }

    // On a bar at the side the numbers stand under their icons.
    _turn() {
        const isUpright = /\beverbar-(left|right)\b/.test(Main.panel.style_class ?? '');
        if (isUpright === this._isUpright)
            return;
        this._isUpright = isUpright;
        const {VERTICAL, HORIZONTAL} = Clutter.Orientation;
        this._box.orientation = isUpright ? VERTICAL : HORIZONTAL;
        for (const {chip} of this._parts)
            chip.orientation = isUpright ? VERTICAL : HORIZONTAL;
        this._box[isUpright ? 'add_style_class_name' : 'remove_style_class_name']('upright');
        if (this._numbers)
            this._write();
    }

    show_(numbers) {
        this._numbers = numbers;
        for (const [part, history] of this._history) {
            const value = part.level ? part.level(numbers) : part.amount(numbers);
            if (value === null)
                continue;
            history.push(value);
            if (history.length > KEEP)
                history.shift();
        }
        this._write();
    }

    _write() {
        const numbers = this._numbers ?? {processor: null, memory: null, temperature: null, network: null};
        const isFahrenheit = this._settings.get_boolean('fahrenheit');
        const spoken = [];
        for (const {part, chip, text, row, more, graph} of this._parts) {
            const isShown = this._settings.get_boolean(part.key);
            // Nothing on the bar about a sensor this computer doesn't have; the menu says so.
            chip.visible = isShown && !(this._numbers && part.isMissing?.(numbers));
            row.visible = isShown;
            if (!isShown)
                continue;
            const now = (this._isUpright && part.short || part.text)(numbers, isFahrenheit);
            if (text.text !== now)
                text.text = now;
            chip[part.isHigh?.(numbers) ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('high');
            if (chip.visible)
                spoken.push(`${part.title} ${now}`);
            if (!this.menu.isOpen)
                continue;
            more.text = part.more(numbers, isFahrenheit);
            const history = this._history.get(part);
            const top = part.level ? 1 : Math.max(1, ...history);
            graph.visible = history.length > 0;
            graph.levels = history.map(value => value / top);
        }
        // With nothing chosen there would be an empty button.
        this.visible = this._parts.some(({chip}) => chip.visible);
        this.accessible_name = `System monitor: ${spoken.join(', ')}`;
    }
});
