"""Stand-ins for GNOME Shell's extensions service and PackageKit, on a private D-Bus bus.

Run as: python3 fake_dbus_services.py <bus address>. Used by test_dbus.py. They follow the real interfaces'
names, paths and signatures (org.gnome.Shell.Extensions as in gnome-shell's data/dbus-interfaces, and
PackageKit's Transaction), including GNOME Shell sending numbers as doubles.
"""

import json
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

SHELL_XML = """
<node>
  <interface name="org.gnome.Shell.Extensions">
    <method name="ListExtensions"><arg type="a{sa{sv}}" direction="out"/></method>
    <method name="GetExtensionInfo"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
    <method name="GetExtensionErrors"><arg type="s" direction="in"/><arg type="as" direction="out"/></method>
    <method name="EnableExtension"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
    <method name="DisableExtension"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
    <method name="OpenExtensionPrefs">
      <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
    </method>
    <signal name="ExtensionStateChanged"><arg type="s"/><arg type="a{sv}"/></signal>
    <property name="ShellVersion" type="s" access="read"/>
    <property name="UserExtensionsEnabled" type="b" access="readwrite"/>
  </interface>
  <interface name="org.example.Test">
    <method name="Calls"><arg type="s" direction="out"/></method>
  </interface>
</node>
"""

PK_XML = """
<node>
  <interface name="org.freedesktop.PackageKit">
    <method name="CreateTransaction"><arg type="o" direction="out"/></method>
  </interface>
</node>
"""

TX_XML = """
<node>
  <interface name="org.freedesktop.PackageKit.Transaction">
    <method name="SetHints"><arg type="as" direction="in"/></method>
    <method name="RefreshCache"><arg type="b" direction="in"/></method>
    <method name="GetUpdates"><arg type="t" direction="in"/></method>
    <method name="Resolve"><arg type="t" direction="in"/><arg type="as" direction="in"/></method>
    <method name="UpdatePackages"><arg type="t" direction="in"/><arg type="as" direction="in"/></method>
    <signal name="Package"><arg type="u"/><arg type="s"/><arg type="s"/></signal>
    <signal name="ErrorCode"><arg type="u"/><arg type="s"/></signal>
    <signal name="Finished"><arg type="u"/><arg type="u"/></signal>
  </interface>
</node>
"""

calls = []
exts = {
    "panel@test.example": {"enabled": False, "error": ""},
    "broken@test.example": {"enabled": True, "error": "TypeError: x is undefined"},
}
props = {"UserExtensionsEnabled": True}


def info(uuid):
    e = exts[uuid]
    state = 3.0 if e["error"] else (1.0 if e["enabled"] else 2.0)
    return {
        "uuid": GLib.Variant("s", uuid), "name": GLib.Variant("s", uuid.split("@")[0]),
        "state": GLib.Variant("d", state), "type": GLib.Variant("d", 1.0), "enabled": GLib.Variant("b", e["enabled"]),
        "error": GLib.Variant("s", e["error"]), "version-name": GLib.Variant("s", "74"),
        "hasPrefs": GLib.Variant("b", True), "canChange": GLib.Variant("b", True),
        "path": GLib.Variant("s", f"/usr/share/gnome-shell/extensions/{uuid}"),
    }


def shell_method(conn, sender, path, iface, method, params, inv):
    args = params.unpack()
    calls.append([method, list(args), path])
    if iface == "org.example.Test":
        inv.return_value(GLib.Variant("(s)", (json.dumps(calls),)))
    elif method == "ListExtensions":
        inv.return_value(GLib.Variant("(a{sa{sv}})", ({u: info(u) for u in exts},)))
    elif method == "GetExtensionInfo":
        inv.return_value(GLib.Variant("(a{sv})", (info(args[0]) if args[0] in exts else {},)))
    elif method == "GetExtensionErrors":
        e = exts.get(args[0], {}).get("error")
        inv.return_value(GLib.Variant("(as)", ([e] if e else [],)))
    elif method in ("EnableExtension", "DisableExtension"):
        uuid = args[0]
        if uuid not in exts:
            inv.return_value(GLib.Variant("(b)", (False,)))
            return
        exts[uuid]["enabled"] = method == "EnableExtension"
        inv.return_value(GLib.Variant("(b)", (True,)))
        conn.emit_signal(None, path, iface, "ExtensionStateChanged", GLib.Variant("(sa{sv})", (uuid, info(uuid))))
    elif method == "OpenExtensionPrefs":
        if args[0] not in exts:
            inv.return_dbus_error("org.gnome.Shell.Extensions.Error.DoesNotExist", f"{args[0]} does not exist")
            return
        inv.return_value(None)


def shell_get(conn, sender, path, iface, name):
    if name == "ShellVersion":
        return GLib.Variant("s", "51.1")
    return GLib.Variant("b", props["UserExtensionsEnabled"])


def shell_set(conn, sender, path, iface, name, value):
    props[name] = value.unpack()
    calls.append(["Set", [name, props[name]]])
    return True


tx_count = [0]
TRUSTED = 1 << 1
# What Resolve reports per package name, as PackageKit's backends write it: Elite from a repository (dnf),
# installed from a file (apt's "manual:local"), and from a repository with no update waiting (apt).
RESOLVE = {
    "elite": "elite;0.1.0-1.fc45;noarch;installed:elite",
    "elite-from-file": "elite-from-file;0.1.0-1;all;manual:local",
    "elite-in-repo": "elite-in-repo;0.1.0-1;all;manual:elite-stable-",
}


ANSWERS = {"closed;1;noarch;x": (48, "Failed to obtain authentication."),
           "no-polkit;1;noarch;x": (48, "Failed to check for authentication: no answer"),
           "offline;1;noarch;x": (2, "No network")}
UPDATE_IDS = ["elite;0.2.0-1.fc45;noarch;elite", "clipperino;2.0.4-1.fc45;noarch;clipperino"]


def pk_method(conn, sender, path, iface, method, params, inv):
    tx_count[0] += 1
    tx = f"/org/freedesktop/PackageKit/tx{tx_count[0]}"
    node = Gio.DBusNodeInfo.new_for_xml(TX_XML)
    conn.register_object(tx, node.interfaces[0], tx_method, None, None)
    inv.return_value(GLib.Variant("(o)", (tx,)))


def tx_method(conn, sender, path, iface, method, params, inv):
    args = params.unpack()
    calls.append([method, list(args)])
    inv.return_value(None)
    if method == "SetHints":
        return

    def emit():
        sig = lambda name, fmt, val: conn.emit_signal(None, path, iface, name, GLib.Variant(fmt, val))  # noqa: E731
        if method == "RefreshCache":
            sig("Finished", "(uu)", (1, 10))
        elif method == "GetUpdates":
            sig("Package", "(uss)", (2, "kernel;6.20.1-200.fc45;x86_64;updates", "Kernel"))
            sig("Package", "(uss)", (2, "elite;0.2.0-1.fc45;noarch;elite", "Elite"))
            sig("Package", "(uss)", (2, "clipperino;2.0.4-1.fc45;noarch;clipperino", "Clipperino"))
            sig("Package", "(uss)", (2, "elitetool;9.0-1.fc45;x86_64;updates", "Not Elite's"))
            sig("Finished", "(uu)", (1, 10))
        elif method == "Resolve":
            for name in args[1]:
                if name in RESOLVE:
                    sig("Package", "(uss)", (1, RESOLVE[name], name))
            sig("Finished", "(uu)", (1, 10))
        elif method == "UpdatePackages":
            flags, ids = args
            if len(ids) == 1 and ids[0] in ANSWERS:         # as pk-transaction.c answers when polkit says no
                sig("ErrorCode", "(us)", ANSWERS[ids[0]])
                sig("Finished", "(uu)", (2, 10))
            elif not flags & TRUSTED:
                sig("ErrorCode", "(us)", (8, "untrusted packages are not allowed"))
                sig("Finished", "(uu)", (2, 10))
            elif ids != UPDATE_IDS:
                sig("ErrorCode", "(us)", (1, f"unexpected packages {ids}"))
                sig("Finished", "(uu)", (2, 10))
            else:
                sig("Finished", "(uu)", (1, 10))
        return False
    GLib.idle_add(emit)


def main():
    conn = Gio.DBusConnection.new_for_address_sync(
        sys.argv[1], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    node = Gio.DBusNodeInfo.new_for_xml(SHELL_XML)
    # Like GNOME Shell: the interface inside the Shell (/org/gnome/Shell) and the prefs helper's copy
    # (/org/gnome/Shell/Extensions). Both names are owned here; the object path tells them apart.
    for path in ("/org/gnome/Shell", "/org/gnome/Shell/Extensions"):
        for iface in node.interfaces:
            conn.register_object(path, iface, shell_method, shell_get, shell_set)
    pk = Gio.DBusNodeInfo.new_for_xml(PK_XML)
    conn.register_object("/org/freedesktop/PackageKit", pk.interfaces[0], pk_method, None, None)
    for name in ("org.gnome.Shell", "org.gnome.Shell.Extensions", "org.freedesktop.PackageKit"):
        Gio.bus_own_name_on_connection(conn, name, Gio.BusNameOwnerFlags.NONE, None, None)
    print("ready", flush=True)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
