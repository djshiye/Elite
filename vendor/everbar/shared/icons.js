// SPDX-License-Identifier: GPL-2.0-or-later
// Our own icons, from the icons/ folder. GNOME colours them like its own.
import Gio from 'gi://Gio';

export const ownIcon = name => new Gio.FileIcon({
    file: Gio.File.new_for_uri(import.meta.url).get_parent().get_parent().resolve_relative_path(`icons/${name}-symbolic.svg`),
});
