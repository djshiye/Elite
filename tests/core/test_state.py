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
