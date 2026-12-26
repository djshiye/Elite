// SPDX-License-Identifier: GPL-2.0-or-later
// Reads the numbers in the background: a slow sensor never holds up the desktop. Nothing leaves this computer.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {bestSensor, busyShare, memory, processorTicks, speed, traffic} from './numbers.js';

const HWMON = '/sys/class/hwmon';

const read = (path, cancellable) => new Promise(resolve => {
    Gio.File.new_for_path(path).load_contents_async(cancellable, (file, result) => {
        try {
            const [, bytes] = file.load_contents_finish(result);
            resolve(new TextDecoder().decode(bytes));
        } catch {
            resolve(null);      // not on this computer
        }
    });
});

const list = (path, cancellable) => new Promise(resolve => {
    Gio.File.new_for_path(path).enumerate_children_async('standard::name', Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_LOW,
        cancellable, (folder, result) => {
            try {
                const children = folder.enumerate_children_finish(result);
                children.next_files_async(256, GLib.PRIORITY_LOW, cancellable, (_c, more) => {
                    try {
                        resolve(children.next_files_finish(more).map(info => info.get_name()));
                    } catch {
                        resolve([]);
                    }
                });
            } catch {
                resolve([]);
            }
        });
});

export class Reader {
    constructor() {
        this._cancellable = new Gio.Cancellable();
        this._sensor = this._findSensor();
        this._before = {};
    }

    stop() {
        this._cancellable.cancel();
    }

    async _findSensor() {
        const found = [];
        for (const chip of await list(HWMON, this._cancellable)) {
            const folder = `${HWMON}/${chip}`;
            const name = (await read(`${folder}/name`, this._cancellable))?.trim();
            for (const input of (await list(folder, this._cancellable)).filter(f => /^temp\d+_input$/.test(f))) {
                const label = (await read(`${folder}/${input.replace('input', 'label')}`, this._cancellable))?.trim() ?? '';
                found.push({name, label, path: `${folder}/${input}`});
            }
        }
        return bestSensor(found)?.path ?? null;
    }

    /** All of it at once: {processor, memory, temperature, network}, each null when it isn't known. */
    async read() {
        const now = GLib.get_monotonic_time() / 1e6;
        const sensor = await this._sensor;
        const [stat, meminfo, net, heat] = await Promise.all(
            ['/proc/stat', '/proc/meminfo', '/proc/net/dev', sensor].map(path => path ? read(path, this._cancellable) : null));
        const {ticks, counted, time} = this._before;
        this._before = {ticks: stat && processorTicks(stat), counted: net && traffic(net), time: now};
        const celsius = heat ? Number(heat) / 1000 : NaN;
        return {
            processor: busyShare(ticks, this._before.ticks),
            memory: meminfo && memory(meminfo),
            temperature: Number.isFinite(celsius) ? celsius : null,
            network: this._before.counted && speed(counted, this._before.counted, now - time),
        };
    }
}
