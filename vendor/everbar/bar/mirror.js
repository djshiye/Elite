// SPDX-License-Identifier: GPL-2.0-or-later
// GNOME has one clock, one system menu and one Activities button. On the other screens the bar shows a live
// picture of them; a click opens the one real menu, right there.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

import {rowFits, writeClock} from './verticalClock.js';

const {VERTICAL, HORIZONTAL} = Clutter.Orientation, {CENTER} = Clutter.ActorAlign;

// The real thing as it is drawn right now, as large as it is there.
const Picture = GObject.registerClass(class EverbarPicture extends Clutter.Clone {
    _init(view, source) {
        super._init({source, x_align: CENTER, y_align: CENTER});
        source.connectObject('notify::size', view.scope.beforeRedraw(() => this.source && this.queue_relayout()), this);
        this.connect('destroy', () => source.disconnectObject(this));
    }

    vfunc_get_preferred_width() {
        return [0, this.source?.width ?? 0];
    }

    vfunc_get_preferred_height() {
        return [0, this.source?.height ?? 0];
    }
});

/** The same icons and texts once more, in a row or a column. */
function copyOf(part, orientation) {
    const [Kind, content] = [[St.Icon, 'gicon'], [St.Label, 'text'], [St.BoxLayout, null]].find(([K]) => part instanceof K) ?? [];
    if (!Kind)
        return null;
    const copy = new Kind({style_class: part.style_class, x_align: CENTER, y_align: CENTER});
    part.bind_property('visible', copy, 'visible', GObject.BindingFlags.SYNC_CREATE);
    if (content) {
        part.bind_property(content, copy, content, GObject.BindingFlags.SYNC_CREATE);
        return copy;
    }
    copy.orientation = orientation;
    copy[orientation === VERTICAL ? 'add_style_class_name' : 'remove_style_class_name']('everbar-vertical');
    for (const child of part.get_children().map(c => copyOf(c, orientation)).filter(Boolean))
        copy.add_child(child);
    return copy;
}

export const MirrorButton = GObject.registerClass(class EverbarMirror extends PanelMenu.Button {
    _init(view, source, element) {
        super._init(0.5, source.accessible_name ?? '', true);
        // GNOME's clock has no name of its own: its text says it.
        this.label_actor = source.label_actor;
        this.view = view;
        this.source = source;
        this.add_style_class_name('everbar-mirror');
        if (element === 'dateMenu')
            this.add_style_class_name('clock-display');
        this._element = element;
        this.fit();

        const click = new Clutter.ClickGesture({recognize_on_press: element !== 'activitiesButton'});
        click.connect('recognize', () => this._activate());
        this.add_action(click);
        this.connect('scroll-event', (_a, event) => source.event(event, false));

        if (element === 'activitiesButton') {
            Main.overview.connectObject(
                'showing', () => this.add_style_pseudo_class('checked'),
                'hiding', () => this.remove_style_pseudo_class('checked'), this);
        }
        // The arrow follows the button the menu was opened from, and GNOME's own one gets it back.
        source.menu?.connectObject?.('open-state-changed', (_m, open) => {
            const here = open && source.menu.sourceActor === this;
            this[here ? 'add_style_pseudo_class' : 'remove_style_pseudo_class']('active');
            if (!open && source.menu.sourceActor === this)
                source.menu.sourceActor = source;
        }, this);
        this.connect('destroy', () => {
            if (source.menu?.sourceActor === this) {
                source.menu.close({animate: false});
                source.menu.sourceActor = source;
            }
        });
    }

    /** Called when a bar moves to another edge. */
    fit() {
        const {source, view} = this;
        const same = view.vertical === view.bar.mainStands;
        // Beside each other also on a bar at the side, if it is wide enough.
        this._lies = !view.vertical || this._element === 'systemMenu' && rowFits(source._indicators, view.clockRoom);
        const look = `${same} ${view.vertical} ${this._lies}`;
        if (look === this._look) {
            this._writeClock?.();
            return;
        }
        this._look = look;
        this._writeClock = null;
        this._shown?.destroy();
        // A picture is only drawn again when the real one changes. But GNOME's clock and icons lie in a row while
        // this bar stands at the side, or the other way round, a picture would not fit.
        this._shown = same || this._element === 'activitiesButton' ? new Picture(view, source.get_first_child())
            : this._element === 'dateMenu' ? this._clock() : this._icons();
        this.add_child(this._shown);
    }

    _clock() {
        const real = this.source._clockDisplay;
        const standing = this.view.vertical;
        const clock = new St.Label({style_class: 'clock', x_align: CENTER, y_align: CENTER, x_expand: true});
        if (standing)
            clock.add_style_class_name('everbar-vertical-clock');
        clock.clutter_text.set({line_alignment: Pango.Alignment.CENTER, ellipsize: Pango.EllipsizeMode.NONE});
        const update = () => {
            if (standing)
                writeClock(clock, real.text, this.view.clockRoom);
            else
                clock.text = real.text;
        };
        real.connectObject('notify::text', update, clock);
        clock.connect('style-changed', () => {
            clock._written = null;
            update();
        });
        this._writeClock = update;
        clock.connect('destroy', () => real.disconnectObject(clock));
        update();
        return clock;
    }

    _icons() {
        const real = this.source._indicators;
        const icons = copyOf(real, this._lies ? HORIZONTAL : VERTICAL);
        // The real ones may be on a bar at the side while this one isn't.
        icons[this.view.vertical ? 'add_style_class_name' : 'remove_style_class_name']('everbar-side-icons');
        const again = () => {
            this._look = null;
            this.fit();
        };
        real.connectObject('child-added', again, 'child-removed', again, icons);
        icons.connect('destroy', () => real.disconnectObject(icons));
        return icons;
    }

    _activate() {
        const {source} = this;
        if (!(source.menu && 'sourceActor' in source.menu) || source.menu.constructor.name === 'PopupDummyMenu') {
            this.view.bar.overview.showOn(this.view);
            Main.overview.toggle();
            return;
        }
        const {menu} = source;
        if (menu.isOpen) {
            const here = menu.sourceActor === this;
            menu.close();
            if (here)
                return;
        }
        menu.sourceActor = this;
        menu.open();
    }

    vfunc_get_preferred_width(forHeight) {
        return this._shown instanceof Picture ? this.source.get_preferred_width(forHeight) : super.vfunc_get_preferred_width(forHeight);
    }
});

/** Whether a menu's button is on `view`. */
export const isOn = (view, actor) => actor instanceof St.Widget && view.panel.contains(actor);
