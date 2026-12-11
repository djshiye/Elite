"""Tests for tools/presentation_pass.py, the build-time pass that derives plain-English wording,
real ranges, choices and units from the extensions' own upstream files.

    python3 -I -m unittest discover -s tests -v
"""
from __future__ import annotations

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pp = load("presentation_pass", "tools/presentation_pass.py")


def key(summary="", description="", type="u", **kw):
    """A parsed schema key, as parse_schema returns it."""
    return dict(type=type, default=kw.get("default"), summary=summary, description=description,
                range=kw.get("range"), choices=kw.get("choices"))


def derive(name, k, ui=None, adj=None):
    return pp.derive_row(name, k, ui or {}, adj or {})


class SentenceCase(unittest.TestCase):
    def test_title_case_is_lowered(self):
        self.assertEqual(pp.sentence_case("Panel Visibility Status"), "Panel visibility status")

    def test_acronyms_and_proper_nouns_survive(self):
        self.assertEqual(pp.sentence_case("Show Osd On GNOME"), "Show OSD on GNOME")
        self.assertEqual(pp.sentence_case("Press Super Key To Open Activities"), "Press Super key to open Activities")

    def test_already_sentence_case_is_untouched(self):
        self.assertEqual(pp.sentence_case("Show the clock in iOS style"), "Show the clock in iOS style")
        self.assertEqual(pp.sentence_case("panel size"), "Panel size")

    def test_mixed_case_keeps_acronym_words(self):
        # An all-caps word of two or more letters is an acronym the extension chose; keep it.
        self.assertEqual(pp.sentence_case("Use The Custom DPI"), "Use the custom DPI")
        self.assertEqual(pp.sentence_case("Use The Custom API"), "Use the custom API")


class TidySubtitle(unittest.TestCase):
    def test_repeating_the_title_is_dropped(self):
        self.assertEqual(pp.tidy_subtitle("Panel visibility status", "Panel"), "")
        self.assertEqual(pp.tidy_subtitle("Change the panel", "Panel"), "")

    def test_cuts_at_eg(self):
        self.assertEqual(pp.tidy_subtitle("Hide things you rarely use, e.g. the clock", "Hide"),
                         "Hide things you rarely use")

    def test_cuts_at_semicolon_and_parentheses(self):
        self.assertEqual(pp.tidy_subtitle("Tint the glass (0 to 100); needs a restart", "Tint"), "Tint the glass")

    def test_drops_a_choice_explanation(self):
        choices = [[0, "Classic"], [1, "Compact"]]
        self.assertEqual(pp.tidy_subtitle("Classic: two panes side by side", "Layout", choices), "")
        self.assertEqual(pp.tidy_subtitle("Pick how the list looks", "Layout", choices), "Pick how the list looks")

    def test_long_text_is_dropped(self):
        self.assertEqual(pp.tidy_subtitle("word " * 40, "Title"), "")


class GVariant(unittest.TestCase):
    def test_integer_prefixes(self):
        self.assertEqual(pp.gvariant("uint32 5", "u"), 5)
        self.assertEqual(pp.gvariant("int64 -7", "x"), -7)
        self.assertEqual(pp.gvariant("byte 0x10", "y"), 16)
        self.assertIsNone(pp.gvariant("nonsense", "i"))

    def test_bool_double_string(self):
        self.assertIs(pp.gvariant("true", "b"), True)
        self.assertIs(pp.gvariant("false", "b"), False)
        self.assertEqual(pp.gvariant("0.25", "d"), 0.25)
        self.assertEqual(pp.gvariant("'#ff0000'", "s"), "#ff0000")
        self.assertEqual(pp.gvariant('"two words"', "s"), "two words")

    def test_string_lists(self):
        self.assertEqual(pp.gvariant("@as []", "as"), [])
        self.assertEqual(pp.gvariant("['<Super>a', '<Alt>b']", "as"), ["<Super>a", "<Alt>b"])
        self.assertIsNone(pp.gvariant("not a list", "as"))


class Derived(unittest.TestCase):
    def test_enum_in_summary_becomes_a_choice(self):
        row = derive("startup", key("Startup status, 0 means desktop, 1 means overview", range=(0, 1)))
        self.assertEqual(row["kind"], "choice")
        self.assertEqual(row["choices"], [[0, "Desktop"], [1, "Overview"]])
        self.assertEqual(row["subtitle"], "")

    def test_enum_must_cover_the_whole_range(self):
        # Only 0 and 1 are named, but the schema allows 0..2: no invented choice list.
        row = derive("mode", key("Mode: 0 means a, 1 means b", range=(0, 2)))
        self.assertNotIn("choices", row)

    def test_enum_labels_with_digits_are_not_choices(self):
        row = derive("mode", key("Mode: 0 means 10 px, 1 means 20 px", range=(0, 1)))
        self.assertNotIn("choices", row)

    def test_special_word_default_is_automatic(self):
        # "Default" is Elite's default only: a value that lets the extension pick is Automatic.
        row = derive("icon-size", key("Icon size", "0 means default", range=(0, 64)))
        self.assertEqual(row["special"], {"0": "Automatic"})

    def test_special_word_hidden_and_disabled(self):
        row = derive("x", key("X", "-1 = disabled, 0 means hidden", type="i", range=(-1, 9)))
        self.assertEqual(row["special"], {"-1": "Off", "0": "Hidden"})

    def test_summary_and_description_swapped(self):
        row = derive("when", key("0 means now, 1 means later", "When it starts", range=(0, 3)))
        self.assertEqual(row["title"], "When it starts")

    def test_ui_wording_wins(self):
        ui = {"dash": dict(title="Dash", subtitle="In the overview", model=None)}
        row = derive("dash", key("Dash visibility status"), ui=ui)
        self.assertEqual((row["title"], row["subtitle"]), ("Dash", "In the overview"))

    def test_range_only_from_the_ui_for_unbounded_keys(self):
        adj = {"panel_gap": (0.0, 48.0, 2.0)}
        row = derive("panel-gap", key("Panel gap"), adj=adj)
        self.assertEqual((row["min"], row["max"], row["step"]), (0, 48, 2))
        bounded = derive("panel-gap", key("Panel gap", range=(0, 10)), adj=adj)
        self.assertNotIn("min", bounded)             # the schema's own range stands, nothing to add

    def test_no_range_invented_without_adjustment(self):
        row = derive("count", key("Count"))
        self.assertNotIn("min", row)
        self.assertNotIn("max", row)

    def test_ui_dropdown_becomes_choices(self):
        ui = {"mode": dict(title="Mode", subtitle="", model=["Automatic", "Always", "Never"])}
        row = derive("mode", key("Mode", range=(0, 2)), ui=ui)
        self.assertEqual(row["choices"], [[0, "Automatic"], [1, "Always"], [2, "Never"]])

    def test_units(self):
        self.assertEqual(derive("hide-delay", key("Hide delay", range=(0, 2000)))["unit"], "ms")
        self.assertEqual(derive("icon-size", key("Icon size", range=(8, 64)))["unit"], "px")
        self.assertEqual(derive("panel-opacity", key("Opacity", range=(0, 100)))["unit"], "%")

    def test_shortcut_flag(self):
        row = derive("toggle", key("Toggle", type="as", default=["<Super>a"]))
        self.assertTrue(row["shortcut"])
        self.assertNotIn("shortcut", derive("names", key("Names", type="as", default=["a", "b"])))

    def test_typographic_apostrophe(self):
        row = derive("x", key("Don't show the panel's border"))
        self.assertEqual(row["title"], "Don’t show the panel’s border")

    def test_other_keys_named_in_text_are_written_as_words(self):
        self.assertEqual(pp.unkey("Show menu for ignore-list", ["ignore-list", "plain"]), "Show menu for ignore list")
        self.assertEqual(pp.unkey("Uses pinned_apps", []), "Uses pinned apps")


class SchemaFiles(unittest.TestCase):
    XML = """<schemalist>
  <enum id="e"><value nick="a" value="0"/><value nick="b" value="1"/></enum>
  <schema id="{id}" path="/x/">
    <key name="n" type="u"><default>uint32 3</default><summary>N</summary><range min="1" max="9"/></key>
    <key name="e" enum="e"><default>'a'</default><summary>E</summary></key>
  </schema>
</schemalist>"""

    def test_template_with_rdnn_placeholder(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.gschema.xml.in"
            f.write_text(self.XML.format(id="@rdnn@"))
            keys = pp.parse_schema(f, "org.example.x")
        self.assertEqual(keys["n"]["range"], (1.0, 9.0))
        self.assertEqual(keys["n"]["default"], 3)
        self.assertEqual(keys["e"]["choices"], ["a", "b"])

    def test_newest_folder_is_read_last(self):
        names = [Path("vendor/m/9/s.xml"), Path("vendor/m/51/s.xml"), Path("vendor/m/50/s.xml")]
        self.assertEqual([p.parent.name for p in sorted(names, key=pp._natural)], ["9", "50", "51"])


class WholeRepo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.stats, cls.notes = pp.build(ROOT)
        cls.disk = (ROOT / pp.OUT_REL).read_text(encoding="utf-8")

    def test_committed_file_is_up_to_date(self):
        self.assertEqual(self.disk, pp.render(self.data),
                         "presentation.generated.json is stale: run python3 -I tools/presentation_pass.py")

    def test_output_is_deterministic(self):
        self.assertEqual(pp.render(pp.build(ROOT)[0]), pp.render(self.data))

    def test_shape(self):
        doc = json.loads(self.disk)
        self.assertTrue(doc["_generated"].startswith("Made by tools/presentation_pass.py"))
        mods = [m for m in doc if m != "_generated"]
        self.assertIn("dash-to-panel", mods)
        self.assertNotIn("fedora-glass", mods)       # a JSON-settings app, no GSettings schema
        self.assertNotIn("wheelguard", mods)
        for m in mods:
            self.assertEqual(set(doc[m]), {"schema", "rows"})

    def test_hidden_and_deprecated_keys_are_skipped(self):
        pres = json.loads((ROOT / "app/elite_app/data/presentation.json").read_text(encoding="utf-8"))
        for mid, hidden in ((m, p.get("hidden", [])) for m, p in pres.items()):
            for k in hidden:
                self.assertNotIn(k, self.data.get(mid, {}).get("rows", {}), f"{mid}.{k}")

    def test_every_row_has_a_readable_title(self):
        for mid, mod in self.data.items():
            if mid == "_generated":
                continue
            names = {k for k in mod["rows"] if re.search(r"[-_]", k)}
            for k, row in mod["rows"].items():
                title = row["title"]
                where = f"{mid}.{k}: {title!r}"
                self.assertTrue(title.strip(), where)
                self.assertIsInstance(row["subtitle"], str, where)
                self.assertNotIn("_", title, where)
                for n in names:
                    named = re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", title, re.I)
                    self.assertIsNone(named, f"{where} names key {n}")

    def test_choice_lists_cover_the_schema_range(self):
        pres = json.loads((ROOT / "app/elite_app/data/presentation.json").read_text(encoding="utf-8"))
        seen = 0
        for mid, mod in self.data.items():
            if mid == "_generated":
                continue
            _schema, keys, _files, _ui, _adj, _scales = pp.load_module(ROOT, mid, pres)
            for k, row in mod["rows"].items():
                if "choices" not in row:
                    continue
                seen += 1
                lo, hi = keys[k]["range"] or pp.INT_TYPES[keys[k]["type"]]
                values = [c[0] for c in row["choices"]]
                self.assertEqual(sorted(values), list(range(int(lo), int(hi) + 1)), f"{mid}.{k}")
                self.assertTrue(all(c[1].strip() for c in row["choices"]), f"{mid}.{k}")
        self.assertGreater(seen, 0)

    def test_numbers_only_where_the_sources_state_them(self):
        pres = json.loads((ROOT / "app/elite_app/data/presentation.json").read_text(encoding="utf-8"))
        for mid, mod in self.data.items():
            if mid == "_generated":
                continue
            _schema, keys, _files, _ui, adj, scales = pp.load_module(ROOT, mid, pres)
            for k, row in mod["rows"].items():
                if "min" not in row:
                    continue
                self.assertLessEqual(row["min"], row["max"], f"{mid}.{k}")
                bounded = keys[k]["range"] is not None
                self.assertFalse(bounded, f"{mid}.{k} has a schema range, nothing to derive")
                if k in scales:
                    self.assertEqual((row["min"], row["max"]), scales[k], f"{mid}.{k}")
                else:
                    self.assertIn(pp.ADJ_ALIAS.get(k, k.replace("-", "_")), adj, f"{mid}.{k}")
                # A slider position (0.33 to 1) is never a setting's range.
                self.assertGreaterEqual(row["max"] - row["min"], 2, f"{mid}.{k}")

    def test_slider_stops_set_in_code(self):
        rows = self.data["dash-to-panel"]["rows"]
        self.assertEqual((rows["tray-padding"]["min"], rows["tray-padding"]["max"]), (-1, 32))
        self.assertEqual(rows["tray-padding"]["special"], {"-1": "Automatic"})
        self.assertEqual((rows["tray-size"]["min"], rows["tray-size"]["max"]), (0, 96))
        self.assertEqual(rows["tray-size"]["special"], {"0": "Automatic"})
        self.assertEqual((rows["global-border-radius"]["min"], rows["global-border-radius"]["max"]), (0, 20))


if __name__ == "__main__":
    unittest.main()
