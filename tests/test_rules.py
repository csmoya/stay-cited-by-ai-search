import json
import unittest
from pathlib import Path

from geo_harness import report
from geo_harness.config import DEFAULT_RULES
from geo_harness.core import Issue, advisory
from geo_harness.rules import BY_ID, EVIDENCE, RULES, run, run_rule, status_of
from tests.helpers import SiteCase, article, page


class Status(unittest.TestCase):
    def test_status_matrix(self):
        self.assertEqual(status_of("block", []), "pass")
        self.assertEqual(status_of("block", [Issue("x")]), "fail")
        self.assertEqual(status_of("block", [advisory("x")]), "warn")
        self.assertEqual(status_of("warn", [Issue("x")]), "warn")

    def test_rule_ids_are_unique_and_documented(self):
        self.assertEqual(len(BY_ID), len(RULES))
        doc = (Path(__file__).resolve().parent.parent / "docs" / "rules.md").read_text(encoding="utf-8")
        for r in RULES:
            level = DEFAULT_RULES[r.id]["level"]
            self.assertIn(r.evidence, EVIDENCE)
            self.assertIn(f"| {r.id} | {level} | {r.evidence} |", doc, f"{r.id} missing or different in docs/rules.md")


class Runner(SiteCase, unittest.TestCase):
    def test_off_rules_do_not_run(self):
        ctx = self.ctx({"index.html": page()})
        self.assertEqual(run_rule(ctx, BY_ID["R3"]).status, "off")

    def test_crashing_check_is_an_error_when_blocking(self):
        ctx = self.ctx({"index.html": page()}, {"rules": {"G3": {"level": "block", "inventory": "missing.txt"}}})
        r = run_rule(ctx, BY_ID["G3"])
        self.assertEqual(r.status, "error")
        self.assertTrue(r.blocking)

    def test_crashing_warn_rule_only_warns(self):
        ctx = self.ctx({"index.html": page()}, {"rules": {"G3": {"level": "warn", "inventory": "missing.txt"}}})
        self.assertEqual(run_rule(ctx, BY_ID["G3"]).status, "warn")

    def test_new_paths_make_page_rules_block(self):
        files = {"guides/a/index.html": page(title="x" * 80, jsonld=[article()])}
        self.assertEqual(run_rule(self.ctx(files), BY_ID["R13"]).status, "warn")
        self.assertEqual(run_rule(self.ctx(files, new=["/guides/a/"]), BY_ID["R13"]).status, "fail")

    def test_a_new_title_without_the_literal_words_only_warns(self):
        files = {"guides/a/index.html": page(title="Take your notes with you")}
        ctx = self.ctx(files, {"target_queries": {"/guides/a/": "export notes"}}, new=["/guides/a/"])
        self.assertEqual(run_rule(ctx, BY_ID["T1"]).status, "warn")

    def test_only(self):
        results = run(self.ctx({"index.html": page()}), ["R9", "R10"])
        self.assertEqual([r.rule.id for r in results], ["R9", "R10"])


class Report(SiteCase, unittest.TestCase):
    def results(self):
        return run(self.ctx({"index.html": page(h1=None)}), ["R9", "R10", "R3"])

    def test_text(self):
        out = report.text(self.results(), "title", color=False)
        self.assertIn("FAIL  R10", out)
        self.assertNotIn("R3", out)
        self.assertTrue(out.endswith("BLOCKED: 1 blocking, 0 warning(s), 1 passed, 1 off"))

    def test_markdown_and_json(self):
        md = report.markdown(self.results(), "title")
        self.assertIn("| FAIL | R10 |", md)
        data = json.loads(report.as_json(self.results()))
        self.assertEqual([d["status"] for d in data], ["off", "pass", "fail"])


if __name__ == "__main__":
    unittest.main()
