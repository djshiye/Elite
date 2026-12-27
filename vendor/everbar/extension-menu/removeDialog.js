// SPDX-License-Identifier: GPL-2.0-or-later
// Asks before an extension is removed: its files are deleted.
import Clutter from 'gi://Clutter';
import * as Dialog from 'resource:///org/gnome/shell/ui/dialog.js';
import * as ExtensionDownloader from 'resource:///org/gnome/shell/ui/extensionDownloader.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';

/** Calls `onClosed` when it is gone, whatever the answer was. */
export function removeDialog({uuid, name}, onClosed) {
    const dialog = new ModalDialog.ModalDialog();
    dialog.contentLayout.add_child(new Dialog.MessageDialogContent({
        title: _('Remove “%s”?').format(name),
        description: _('The extension is deleted from this computer. You can install it again later.'),
    }));
    dialog.addButton({label: _('Cancel'), action: () => dialog.close(), key: Clutter.KEY_Escape, default: true});
    dialog.addButton({label: _('Remove'), action: () => {
        dialog.close();
        ExtensionDownloader.uninstallExtension(uuid);
    }}).add_style_class_name('everbar-remove');
    dialog.connect('closed', onClosed);
    return dialog;
}
