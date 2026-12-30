"""End to end on example/: the fictional site fails exactly the rules it was built to fail."""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from geo_harness.cli import main

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
SITE = str(EXAMPLE / "site")


def cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class Example(unittest.TestCase):
    def test_searches_against_the_site(self):
        searches = str(EXAMPLE / "panel-searches.csv")
        code, out = cli("panel", "fanout", searches, "--site", SITE)
        self.assertEqual(code, 0)
        self.assertIn("page: /guides/export-notes-to-markdown/", out)
        self.assertEqual(cli("panel", "fanout", searches, "--config", str(EXAMPLE / "geo.json"))[0], 2)
        out = cli("panel", "gap", searches, "--config", str(EXAMPLE / "geo.json"))[1]
        self.assertRegex(out, r"2  no-search.*\n +2  not-retrieved.*\n +1  not-cited")

    def test_backlinks_put_cited_sites_first(self):
        code, out = cli("backlinks", str(EXAMPLE / "backlinks-quillpad.csv"), "--config", str(EXAMPLE / "geo.json"),
                        "--panel", str(EXAMPLE / "panel-sample.csv"))
        self.assertEqual(code, 0)
        self.assertLess(out.index("https://notes-review.example"), out.index("https://forum.example.net"))

    def test_check_blocks_on_the_planted_failures(self):
        code, out = cli("check", SITE, "--format", "json", "--today", "2026-12-11")
        status = {r["id"]: r["status"] for r in json.loads(out)}
        self.assertEqual(code, 1)
        self.assertEqual(sorted(k for k, v in status.items() if v == "fail"), ["G3", "R10", "R11", "R12", "R16", "R17", "R18", "R20", "R8", "R9"])
        self.assertEqual(sorted(k for k, v in status.items() if v == "warn"), ["C1", "R13", "R14", "R15", "R19", "R25", "T1", "T2"])

    def test_clean_subset_passes(self):
        code, out = cli("check", SITE, "--only", "R1,R2,R7,G1,G2", "--today", "2026-12-11")
        self.assertEqual(code, 0)
        self.assertIn("READY", out)

    def test_new_page_is_held_to_the_bar(self):
        code, out = cli("check", SITE, "--only", "T2", "--new", "/guides/export-notes-as-markdown-files/")
        self.assertEqual(code, 1)
        self.assertIn("similarity", out)

    def test_markdown_dashboard_file(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        cli("check", SITE, "--md", str(tmp / "dash.md"), "--today", "2026-12-11")
        self.assertIn("| FAIL | G3 |", (tmp / "dash.md").read_text())

    def test_inventory(self):
        code, out = cli("inventory", SITE)
        self.assertEqual(code, 0)
        self.assertIn("/guides/export-notes-to-markdown/", out.split())
        self.assertNotIn("/drafts/new-editor/", out)

    def test_panel_template_and_summary(self):
        code, out = cli("panel", "template", "--config", str(EXAMPLE / "geo.json"), "--repetitions", "2")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1 + (4 + 2) * 3 * 2)
        code, out = cli("panel", "summary", str(EXAMPLE / "panel-sample.csv"), "--config", str(EXAMPLE / "geo.json"))
        self.assertEqual(code, 0)
        self.assertIn("95% CI", out)
        self.assertNotIn("example.com\n", out)
        self.assertIn("Why answers do not pick the brand", out)
        self.assertIn("buyer     n=12", out)

    def test_panel_gap_cited_and_collect(self):
        csv_path, cfg = str(EXAMPLE / "panel-sample.csv"), str(EXAMPLE / "geo.json")
        code, out = cli("panel", "gap", csv_path, "--config", cfg)
        self.assertEqual(code, 0)
        self.assertIn("forum", out)
        self.assertNotIn("example.com/guides", out)
        code, out = cli("panel", "cited", csv_path, "--config", cfg)
        self.assertEqual(code, 0)
        self.assertIn("15             https://example.com/guides/export-notes-to-markdown/", out)
        tmp = Path(tempfile.mkdtemp())
        shutil.copy(csv_path, tmp / "p.csv")
        code, out = cli("panel", "collect", str(tmp / "p.csv"), "--config", cfg)  # no claude rows pending
        self.assertEqual(code, 0)
        self.assertIn("asked 0, saved 0", out)

    def test_panel_duplicate_rows_conflict(self):
        tmp = Path(tempfile.mkdtemp())
        lines = (EXAMPLE / "panel-sample.csv").read_text().splitlines()
        second = lines[1].replace(",1,1,quillpad", ",0,1,quillpad", 1)
        (tmp / "p.csv").write_text("\n".join([lines[0], lines[1], second]) + "\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = cli("panel", "summary", str(tmp / "p.csv"), "--config", str(EXAMPLE / "geo.json"))
        self.assertEqual(code, 2)
        self.assertIn("conflicting observations in rows 2 and 3", err.getvalue())
        (tmp / "p.csv").write_text("\n".join([lines[0], lines[1], lines[1]]) + "\n")
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli("panel", "summary", str(tmp / "p.csv"), "--config", str(EXAMPLE / "geo.json"))[0], 0)
        self.assertIn("duplicate observation, rows 2 and 3", err.getvalue())

    def test_missing_site_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli("check", str(EXAMPLE / "nope"))[0], 2)

    def test_rules_lists_every_rule(self):
        code, out = cli("rules", "--config", str(EXAMPLE / "geo.json"))
        rules, evidence = out.strip().split("\n\n")
        self.assertEqual((len(rules.splitlines()), len(evidence.splitlines())), (32, 4))


if __name__ == "__main__":
    unittest.main()
