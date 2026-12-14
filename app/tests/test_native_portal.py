"""The file chooser portal client: what it asks the portal and what it makes of the answer.

A stand-in bus plays the portal: it records the call and answers on the request path the client
predicted, as xdg-desktop-portal does.
"""

from __future__ import annotations

from gi.repository import GLib

from elite_app.native import portal


class FakeBus:
    def __init__(self, code=0, uris=("file:///home/me/Documents/Elite%20setup.elite",), fail=False):
        self.code, self.uris, self.fail = code, list(uris), fail
        self.calls, self.subs, self.unsubscribed = [], {}, []

    def get_unique_name(self):
        return ":1.42"

    def signal_subscribe(self, sender, iface, member, path, arg0, flags, cb):
        sid = len(self.subs) + 1
        self.subs[sid] = (sender, iface, member, path, cb)
        return sid

    def signal_unsubscribe(self, sid):
        self.unsubscribed.append(sid)

    def call(self, name, path, iface, method, params, reply_type, flags, timeout, cancellable, cb):
        self.calls.append((name, path, iface, method, params.unpack()))
        if self.fail:
            cb(self, "fail")
            return
        cb(self, "ok")
        for _sid, (_s, _i, member, sub_path, scb) in list(self.subs.items()):
            if member == "Response":
                results = {"uris": GLib.Variant("as", self.uris)} if self.uris else {}
                scb(self, ":1.7", sub_path, portal.REQUEST, "Response",
                    GLib.Variant("(ua{sv})", (self.code, results)))

    def call_finish(self, res):
        if res == "fail":
            raise GLib.Error.new_literal(GLib.quark_from_string("g-dbus-error-quark"), "no portal", 2)
        return GLib.Variant("(o)", ("/x",))


def test_save_asks_for_the_name_and_gets_the_path():
    bus, got = FakeBus(), []
    portal.FileChooser(bus).save("Save your setup", "Elite setup.elite", lambda p, e: got.append((p, e)), "/home/me/Documents")
    (name, path, iface, method, (parent, title, opts)), = bus.calls
    assert (name, path, iface, method) == (portal.BUS_NAME, portal.PATH, portal.IFACE, "SaveFile")
    assert title == "Save your setup" and opts["current_name"] == "Elite setup.elite"
    assert bytes(opts["current_folder"]) == b"/home/me/Documents\0"
    token = opts["handle_token"]
    (_s, _i, _m, sub_path, _cb), = bus.subs.values()
    assert sub_path == f"{portal.PATH}/request/1_42/{token}"
    assert got == [("/home/me/Documents/Elite setup.elite", "")]
    assert bus.unsubscribed == [1]


def test_cancel_and_remote_files_and_no_portal():
    got = []
    portal.FileChooser(FakeBus(code=1)).open("Load", lambda p, e: got.append((p, e)))
    portal.FileChooser(FakeBus(uris=["https://example.com/x.elite"])).open("Load", lambda p, e: got.append((p, e)))
    portal.FileChooser(FakeBus(fail=True)).open("Load", lambda p, e: got.append((p, e)))
    portal.FileChooser(None).open("Load", lambda p, e: got.append((p, e)))
    assert got[0] == (None, "")
    assert got[1] == (None, "Elite can only use files on this computer.")
    assert got[2] == got[3] == (None, portal.NO_PORTAL)
