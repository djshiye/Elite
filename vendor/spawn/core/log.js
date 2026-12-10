// Logging helpers. Every message is prefixed with "[spawn]".
//
// Public API:
//   log(...args)    informational (console.log)
//   warn(...args)   console.warn
//   error(msg, err?) console.error; when err is an Error its stack is appended
//   debug(...args)  console.debug
//
// This module has no imports so it is usable from unit tests under gjs -m.
const PREFIX = '[spawn]';
function describe(err) {
    if (err instanceof Error)
        return `${err.message}${err.stack ? `\n${err.stack}` : ''}`;
    return String(err);
}
export function log(...args) {
    console.log(PREFIX, ...args);
}
export function warn(...args) {
    console.warn(PREFIX, ...args);
}
export function debug(...args) {
    console.debug(PREFIX, ...args);
}
export function error(message, err) {
    if (err === undefined)
        console.error(PREFIX, 'ERROR:', message);
    else
        console.error(PREFIX, 'ERROR:', `${message}: ${describe(err)}`);
}
