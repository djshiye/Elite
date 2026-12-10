// The shell notification shown once after a package update: "Spawn was updated to 1.8.0" with two actions, Log Out…
// (GNOME's own confirmation dialog) and What's New (the CHANGELOG on GitHub).
//
// Public API:
//   notifyUpdate(version: string, repoUrl: string): void
import Gio from 'gi://Gio';
import { gettext as _ } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import { error } from '../core/log.js';
import { changelogUrl, UPDATE_DETAIL, updateTitle } from '../core/updateNotice.js';
import { systemActions } from './widgets/powerActions.js';
export function notifyUpdate(version, repoUrl) {
    try {
        const source = new MessageTray.Source({ title: 'Spawn', iconName: 'software-update-available-symbolic' });
        Main.messageTray.add(source);
        const notification = new MessageTray.Notification({ source, title: updateTitle(version), body: UPDATE_DETAIL });
        notification.addAction(_('Log Out…'), () => systemActions()?.activateLogout());
        if (repoUrl !== '') {
            notification.addAction(_('What’s New'), () => {
                try {
                    Gio.AppInfo.launch_default_for_uri(changelogUrl(repoUrl), null);
                }
                catch (e) {
                    error('cannot open the changelog', e);
                }
            });
        }
        source.addNotification(notification);
    }
    catch (e) {
        // never lose the message because the richer notification failed
        error('update notification with actions failed', e);
        Main.notify(updateTitle(version), UPDATE_DETAIL);
    }
}
