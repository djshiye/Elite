import json
import os
import stat
import threading
import unittest

from helpers import fresh_dirs

from elite.state import State, state_dir


class StateFile(unittest.TestCase):
    def setUp(self):
        self.root = fresh_dirs()

    def test_private_and_atomic(self):
        with State.locked() as st:
            st.set_up["panel"] = {"elite_version": "0.1.0", "at": "now"}
        path = state_dir() / "state.json"
        self.assertEqual(path, self.root / "state" / "elite" / "state.json")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(json.loads(path.read_text())["set_up"]["panel"]["elite_version"], "0.1.0")
        self.assertEqual([p.name for p in path.parent.iterdir() if p.name.startswith(".state-")], [])

    def test_damaged_file_is_set_aside(self):
        path = state_dir() / "state.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        st = State().load()
        self.assertEqual(st.set_up, {})
        self.assertTrue(path.with_suffix(".json.damaged").exists())

    def test_wrong_shapes_are_ignored(self):
        path = state_dir() / "state.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"state_version": 1, "set_up": [], "replaced": "x"}))
        st = State().load()
        self.assertEqual((st.set_up, st.replaced, st.failed), ({}, {}, {}))

    def test_a_newer_format_is_never_thrown_away(self):
        """Going back from a later Elite: what is known here is used, the rest is kept, and so is that file."""
        path = state_dir() / "state.json"
        path.parent.mkdir(parents=True)
        newer = {"state_version": 2, "set_up": {"panel": {"elite_version": "2.0.0", "at": "x", "mood": 1}},
                 "replaced": {"panel": ["a@b"]}, "something_new": {"k": [1]}}
        path.write_text(json.dumps(newer))
        with State.locked() as st:
            self.assertEqual(st.set_up["panel"]["elite_version"], "2.0.0")
            st.add_replaced("tray", "c@d")
        now = json.loads(path.read_text())
        self.assertEqual(now["replaced"], {"panel": ["a@b"], "tray": ["c@d"]})
        self.assertEqual((now["something_new"], now["set_up"]["panel"]["mood"]), ({"k": [1]}, 1))
        self.assertEqual(json.loads((path.parent / "state.json.v2").read_text()), newer)

    def test_a_file_without_a_version_is_used(self):
        path = state_dir() / "state.json"
        path.parent.mkdir(parents=True)
        for version in ({}, {"state_version": None}, {"state_version": "1"}, {"state_version": True}):
            path.write_text(json.dumps({"set_up": {"panel": {}}, **version}))
            self.assertEqual(State().load().set_up, {"panel": {}})

    def test_the_format_stays_through_1_x(self):
        """docs/STABILITY.md: these keys keep their names and meaning in every Elite 1.x. Add, never take away."""
        from elite import state
        self.assertEqual(state.STATE_VERSION, 1)
        self.assertLessEqual({"set_up", "failed", "replaced", "taken_over", "own_copy", "login_glass", "versions",
                              "left"}, set(state.KEYS))

    def test_saved_even_when_the_caller_fails(self):
        with self.assertRaises(RuntimeError):
            with State.locked() as st:
                st.add_replaced("panel", "a@b")
                raise RuntimeError
        self.assertEqual(State().load().replaced, {"panel": ["a@b"]})

    def test_lock_serialises_writers(self):
        def bump():
            for _ in range(20):
                with State.locked() as st:
                    n = st.set_up.get("count", {"n": 0})["n"]
                    st.set_up["count"] = {"n": n + 1}
        threads = [threading.Thread(target=bump) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(State().load().set_up["count"]["n"], 80)

    def test_relative_xdg_state_home_is_ignored(self):
        os.environ["XDG_STATE_HOME"] = "relative/path"
        self.assertTrue(str(state_dir()).endswith(".local/state/elite"))


if __name__ == "__main__":
    unittest.main()
