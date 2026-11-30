"""backlog.py: list, add, tick and amend on the backlog file and nothing else; atomic; refusals."""
from __future__ import annotations

import os

import helpers as h

BACKLOG = """# To do

## Now

- [ ] **alpha Alpha thing** (host). Open. Added 2026-10-01.
- [x] **beta-two Beta thing** (host). Done. Added 2026-10-01. Done 2026-10-02.

## Next

### Features

- [ ] **gamma Gamma thing** (the Operator). Waits. Added 2026-10-03.

## Decisions for the Operator

- [ ] **delta Decide** (the Operator). Added 2026-10-04.
"""


class Backlog(h.RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.root / "TODO.md"
        h.write(self.path, BACKLOG)
        self.env["DEVHOST_TODAY"] = "2026-11-30"
        self.env.pop("DEVHOST_BACKLOG", None)
        self.env.pop("DEVHOST_RECORDS_DIR", None)

    def bl(self, *args: str):
        return h.run(["backlog", *args], self.root, self.env)

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def test_list_shows_open_items_and_filters(self):
        out = self.bl("list").stdout
        self.assertIn("**alpha ", out)
        self.assertIn("**gamma ", out)
        self.assertNotIn("beta-two", out)
        only = self.bl("list", "waits").stdout
        self.assertIn("gamma", only)
        self.assertNotIn("alpha", only)
        self.assertIn("no open items", self.bl("list", "nothing-like-this").stdout)

    def test_add_appends_a_well_formed_item_before_the_decisions(self):
        done = self.bl("add", "new-thing", "A new thing", "host", "Why it matters")
        self.assertEqual(done.returncode, 0, done.stderr)
        text = self.text()
        line = "- [ ] **new-thing A new thing** (host). Why it matters. Added 2026-11-30."
        self.assertIn(line, text)
        self.assertLess(text.index(line), text.index("## Decisions for the Operator"))
        self.assertGreater(text.index(line), text.index("**gamma "))
        self.assertEqual(h.load("verify").backlog_ids(self.root), [])
        # the rest is byte for byte what it was
        self.assertEqual(text.replace(line + "\n", ""), BACKLOG)

    def test_add_defaults_the_owner_and_may_have_no_body(self):
        self.assertEqual(self.bl("add", "plain-item", "Plain").returncode, 0)
        self.assertIn("- [ ] **plain-item Plain** (host). Added 2026-11-30.", self.text())

    def test_add_refuses_a_duplicate_a_bad_id_and_bad_text(self):
        for args in (("alpha", "x"), ("beta-two", "x"), ("Bad_Id", "x"), ("two words", "x"), ("-x", "x"), ("a" * 61, "x"),
                     ("ok-id", ""), ("ok-id", "two\nlines"), ("ok-id", "bold **x**"), ("ok-id", "t", "host", "a\nb"),
                     ("ok-id",), ("ok-id", "t", "h", "b", "extra")):
            done = self.bl("add", *args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("backlog:", done.stderr)
        self.assertEqual(self.text(), BACKLOG)

    def test_tick_marks_and_appends_done(self):
        self.assertEqual(self.bl("tick", "alpha", "merged in #12.").returncode, 0)
        self.assertIn("- [x] **alpha Alpha thing** (host). Open. Added 2026-10-01. Done 2026-11-30: merged in #12.", self.text())
        self.assertEqual(self.bl("tick", "gamma").returncode, 0)
        self.assertIn("**gamma Gamma thing** (the Operator). Waits. Added 2026-10-03. Done 2026-11-30.\n", self.text())
        self.assertEqual(self.text().count("[x]"), 3)

    def test_tick_refuses_unknown_ticked_and_bad_ids(self):
        for args in (("nope",), ("beta-two",), ("Bad Id",), (), ("alpha", "a\nb")):
            self.assertEqual(self.bl("tick", *args).returncode, 2, args)
        self.assertEqual(self.text(), BACKLOG)

    def test_amend_adds_an_item_and_never_rewrites_the_item(self):
        self.assertEqual(self.bl("amend", "alpha", "also cover beta").returncode, 0)
        text = self.text()
        self.assertIn("- [ ] **amend-alpha Amend alpha: also cover beta** (host). Added 2026-11-30.", text)
        self.assertIn("- [ ] **alpha Alpha thing** (host). Open. Added 2026-10-01.\n", text)
        self.assertEqual(self.bl("amend", "alpha", "and more").returncode, 0)
        self.assertIn("**amend-alpha-2 ", self.text())
        self.assertEqual(self.bl("amend", "missing", "x").returncode, 2)

    def test_only_the_backlog_file_is_touched_and_records_dir_is_used(self):
        records = self.base / "records"
        h.write(records / "TODO.md", BACKLOG)
        self.env["DEVHOST_RECORDS_DIR"] = str(records)
        self.assertEqual(self.bl("add", "in-records", "There").returncode, 0)
        self.assertIn("**in-records ", (records / "TODO.md").read_text(encoding="utf-8"))
        self.assertEqual(self.text(), BACKLOG)
        leftovers = [p.name for p in records.iterdir()]
        self.assertEqual(leftovers, ["TODO.md"])

    def test_a_missing_backlog_and_unknown_verbs_are_refused(self):
        self.path.unlink()
        self.assertEqual(self.bl("list").returncode, 2)
        h.write(self.path, BACKLOG)
        self.assertEqual(self.bl("delete", "alpha").returncode, 2)
        self.assertEqual(self.bl().returncode, 2)
        self.assertEqual(self.bl("--help").returncode, 0)

    def test_the_file_mode_is_kept(self):
        os.chmod(self.path, 0o640)
        self.assertEqual(self.bl("add", "mode-item", "Mode").returncode, 0)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
