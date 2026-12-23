"""Public fixtures are synthetic and use the column names of actual exports."""
import contextlib
import io
import json
import unittest

from geo_harness import panel, report
from geo_harness.exports import metrics_report
from geo_harness.refreshes import read_export
from geo_harness.rules import run
from tests.helpers import SiteCase, page
from tests.test_cli import EXAMPLE, SITE, cli


class Metrics(SiteCase, unittest.TestCase):
    def sample(self, text):
        return self.site_dir({"export.csv": text}) / "export.csv"

    def test_ai_export_without_position(self):
        path = self.sample("\ufeffPáginas principales,Clics,Impresiones,CTR\nhttps://example.com/a,0,9,0%\n")
        self.assertEqual(read_export(path, "https://example.com"), {"/a/": {"clicks": 0, "impressions": 9}})

    def test_google_ai_export_is_labelled_and_totalled(self):
        path = self.sample("Páginas principales,Clics,Impresiones,CTR\nhttps://example.com/a,1,9,11%\nhttps://example.com/b,0,2,0%\n")
        data = metrics_report(path, "google-ai")
        self.assertEqual((data["clicks"], data["impressions"], data["pages"]), (1, 11, 2))
        self.assertIn("never add them", data["surface"])

    def test_reordered_fields_and_decimal_comma(self):
        path = self.sample('Impressions,Top pages,Position,Clicks\n12,/a,"4,3",2\n')
        self.assertEqual(read_export(path, "https://example.com")["/a/"]["position"], 4.3)

    def test_foreign_host_preserved(self):
        path = self.sample('page,clicks,impressions\nhttps://other.example/x,1,3\n/x/,1,4\n')
        self.assertEqual(len(read_export(path, "https://example.com")), 2)

    def test_bad_exports_fail_visibly(self):
        header = "page,clicks,impressions\n"
        for text in [header, header + "/a,0,\n", header + "/a,0,1\n/a/,1,2\n",
                     header + "/a,1\n", header + "/a,-2,3\n", header + ",0,2\n",
                     "Date,Clicks,Impressions\n2026-01-01,2,3\n",
                     "page,clicks,clicks,impressions\n/a,1,2,3\n"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_export(self.sample(text), "https://example.com")

    def test_bing_daily_mean_not_distinct_pages(self):
        path = self.sample("Date,Citations,Cited Pages\n12/12/2026 12:00:00 AM,0,0\n12/13/2026,3,1\n")
        code, out = cli("metrics", "bing-ai", str(path))
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual((data["mean_daily_cited_pages"], data["citations"]), (0.5, 3))
        self.assertEqual(data["last_day"], "2026-12-13")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli("metrics", "pages", str(path))[0], 2)

    def test_daily_has_no_synthetic_zero_days(self):
        path = self.sample("Fecha,Clics,Impresiones,CTR\n2026-12-03,0,0,\n2026-12-01,1,8,12.5%\n")
        data = metrics_report(path, "daily")
        self.assertEqual((data["observed_days"], data["first_day"], data["clicks"]), (2, "2026-12-01", 1))


class Diagnostics(SiteCase, unittest.TestCase):
    def test_only_terminal_shortens(self):
        ctx = self.ctx({f"x{i}/index.html": page(robots="nosnippet") for i in range(12)})
        results = run(ctx, ["R9"])
        issues = json.loads(report.as_json(results))[0]["issues"]
        self.assertEqual(len(issues), 12)
        self.assertIn("/x9/", {i["url"] for i in issues})
        self.assertIn("7 more", report.text(results, "title"))
        self.assertIn("/x9/", report.markdown(results, "title"))

    def test_partial_exclusion_warns(self):
        ctx = self.ctx({"index.html": page(body="<span data-nosnippet>price</span>")})
        self.assertEqual(run(ctx, ["R9"])[0].status, "warn")

    def test_none_removes_indexability(self):
        self.assertNotIn("/", self.ctx({"index.html": page(robots="none")}).site.indexable)

    def test_panel_separate_denominators_and_dates(self):
        rows = [dict(date="2026-01-01", engine="a", variant="base", mentions="1", cites=""),
                dict(date="2026-01-02", engine="a", variant="base", mentions="", cites="0")]
        out = panel.format_summary(panel.answered(rows))
        self.assertIn("cites unobserved", out)
        self.assertIn("mentions unobserved", out)
        self.assertIn("cites 0/1", out)
        self.assertNotIn("cites 0/2", out)

    def test_invalid_flag(self):
        with self.assertRaises(ValueError):
            panel.answered([{"mentions": "yes", "cites": "1"}])

    def test_panel_sources_preserve_query_and_case(self):
        row = dict(engine="x", date="2026-12-01", variant="base", prompt_id="a", repetition="1",
                   sources="https://v.test/?v=A;https://v.test/?v=A;https://v.test/?v=a")
        cfg = {"own_domains": [], "prompts": [], "brand_prompts": []}
        data = panel.url_report([row], cfg, "https://example.com")[0]
        self.assertEqual(data["sources"], {"https://v.test/?v=A": 1, "https://v.test/?v=a": 1})
        with self.assertRaises(ValueError):
            panel.url_report([row, row], cfg, "https://example.com")

    def test_spanish_panel(self):
        path = self.site_dir({"panel.csv": "fecha,motor,variante,menciona,cita,fuentes\n"
                              "2026-12-01,engine,es,1,,https://example.com/\n"}) / "panel.csv"
        code, out = cli("panel", "summary", str(path))
        self.assertEqual(code, 0)
        self.assertIn("cites unobserved", out)

    def test_encryption_mismatch(self):
        code, out = cli("panel", "urls", str(EXAMPLE / "panel-sample.csv"), "--site", SITE)
        self.assertEqual(code, 0)
        rows = [r for r in json.loads(out) if r["prompt_id"] == "3"]
        self.assertEqual([sum(r[k] for r in rows) for k in ("answers", "own_links", "expected_hits")],
                         [12, 5, 0])
        self.assertTrue(all(any(i["rule"] == "R9" for i in r["findings"]) for r in rows))


class Cohorts(SiteCase, unittest.TestCase):
    def test_example_does_not_count_missing_as_zero(self):
        code, out = cli("cohorts", str(EXAMPLE / "cohorts.csv"), "--as-of", "2026-12-16")
        self.assertEqual(code, 0)
        discovery, manual, recent = json.loads(out)
        self.assertEqual(manual["any_citation_28d"]["rate"], 0.5)
        self.assertEqual(discovery["any_impression_28d"]["rate"], 0)
        self.assertIsNone(discovery["any_citation_28d"]["rate"])
        self.assertEqual(recent["indexed_d14"]["eligible"], 1)
        self.assertEqual(recent["indexed_d14"]["observed"], 0)
        self.assertEqual(recent["any_impression_28d"]["eligible"], 0)

    def test_boundary_and_language(self):
        path = self.site_dir({"table.csv": "url,published,language,group,indexed_d14,impressions_28d,citations_28d\n"
                              "/a,2026-12-01,en,test,1,3,0\n/b,2026-12-02,es,test,1,2,1\n"}) / "table.csv"
        a, b = json.loads(cli("cohorts", str(path), "--as-of", "2026-12-29")[1])
        self.assertEqual(a["any_impression_28d"]["rate"], 1)
        self.assertIsNone(b["any_impression_28d"]["rate"])

    def test_bad_cohort(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli("cohorts", str(EXAMPLE / "cohorts.csv"), "--as-of", "2026-01-01")[0], 2)
