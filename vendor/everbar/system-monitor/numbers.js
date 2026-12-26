// SPDX-License-Identifier: GPL-2.0-or-later
// Reads the kernel's own tables. Free of GNOME imports, so the tests run it on its own.

/** /proc/stat: what all processors together have done since the start, in ticks. */
export function processorTicks(text) {
    const numbers = text.match(/^cpu +(.*)$/m)?.[1].trim().split(/ +/).map(Number);
    if (!numbers || numbers.length < 5)
        return null;
    // user nice system idle iowait irq softirq steal; guests are in the first two already.
    const total = numbers.slice(0, 8).reduce((sum, n) => sum + n, 0);
    return {total, idle: numbers[3] + numbers[4]};
}

/** How busy between two readings, from 0 to 1; null when that can't be told. */
export function busyShare(before, now) {
    const total = now && before ? now.total - before.total : 0;
    return total > 0 ? Math.min(1, Math.max(0, 1 - (now.idle - before.idle) / total)) : null;
}

/** /proc/meminfo, in bytes. */
export function memory(text) {
    const read = name => Number(text.match(new RegExp(`^${name}: +(\\d+) kB`, 'm'))?.[1] ?? NaN) * 1024;
    const total = read('MemTotal');
    const used = total - read('MemAvailable');
    return Number.isFinite(used) && total > 0 ? {total, used, share: used / total} : null;
}

// Not real ones: what goes through them is counted at the real one as well.
const VIRTUAL = /^(lo|veth|docker|br-|virbr|tun|tap|wg|vnet|tailscale|podman)/;

/** /proc/net/dev: bytes received and sent since the start, for each connection. */
export function traffic(text) {
    const found = new Map();
    for (const [, name, numbers] of text.matchAll(/^ *([^:\s]+): *(.*)$/gm)) {
        if (VIRTUAL.test(name))
            continue;
        const all = numbers.trim().split(/ +/).map(Number);
        found.set(name, {down: all[0] || 0, up: all[8] || 0});
    }
    return found;
}

/** Bytes per second between two readings `seconds` apart. A connection that is new counts from the next one on. */
export function speed(before, now, seconds) {
    if (!before || !(seconds > 0))
        return null;
    const sum = {down: 0, up: 0};
    for (const [name, {down, up}] of now) {
        const last = before.get(name);
        if (last) {
            sum.down += Math.max(0, down - last.down) / seconds;
            sum.up += Math.max(0, up - last.up) / seconds;
        }
    }
    return sum;
}

const SENSORS = ['k10temp', 'zenpower', 'coretemp', 'cpu_thermal', 'cpu-thermal', 'x86_pkg_temp', 'acpitz'];
const LABELS = [/^Tdie$/, /^Package/, /^Tctl$/];

/** The best of `sensors`, [{name, label, path}], for the processor's temperature; null if none is. */
export function bestSensor(sensors) {
    const rank = ({name, label}) => {
        const at = LABELS.findIndex(l => l.test(label));
        return SENSORS.indexOf(name) * 10 + (at < 0 ? LABELS.length : at);
    };
    return sensors.filter(s => SENSORS.includes(s.name)).sort((a, b) => rank(a) - rank(b))[0] ?? null;
}

export const percent = share => share === null ? '–' : `${Math.round(share * 100)}%`;
export const degrees = (celsius, isFahrenheit) => celsius === null ? '–'
    : `${Math.round(isFahrenheit ? celsius * 9 / 5 + 32 : celsius)}°`;

/** "7.2 GB", in the units GNOME uses. */
export function size(bytes) {
    const units = ['B', 'kB', 'MB', 'GB', 'TB'];
    let n = bytes, i = 0;
    while (n >= 999.5 && i < units.length - 1) {
        n /= 1000;
        i++;
    }
    return `${n < 9.95 && i > 1 ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}

/** Memory, counted the way memory is sold: "15.5 GiB", as GNOME's Settings says it. */
export const memorySize = bytes => (bytes / 1024 ** 3).toFixed(1);

/** For a narrow bar: "1.4M" for 1.4 MB per second. */
export const shortRate = bytes => size(bytes).replace(/ (.)B?$/, (_all, unit) => unit === 'B' ? '' : unit);

export const rate = bytes => `${size(bytes)}/s`;
