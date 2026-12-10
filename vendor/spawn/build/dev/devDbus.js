// RELEASE replacement for src/dev/devDbus.ts: the dev D-Bus interface does not exist in a release build.
// Copied over the real file by tools/build.sh --release.
export class DevExporter {
    constructor(_scope, _settings, _host) {
    }
    start() {
    }
    attach(_connection) {
    }
    dispose() {
    }
}
