import io
import unittest
import zipfile
from contextlib import redirect_stdout

from geo_harness import cli, panel, queries
from tests.helpers import SiteCase, page

CSV = ("Top queries,Clicks,Impressions,CTR,Position\n"
       "export notes markdown,3,40,7.5%,6.2\n"
       "markdown export guide notes,0,30,0%,12\n"
       "acme notes login,5,10,50%,1\n"
       "encrypt vault,0,90,0%,38\n")


class Queries(SiteCase, unittest.TestCase):
    def site(self):
        return {"guides/md/index.html": page(title="Export notes to Markdown | Acme", h1="x"),
                "guides/long/index.html": page(title="A very long title about vault encryption that keeps going on", h1="y"),
                "q.csv": CSV}

    def test_close_queries_get_their_guide_and_a_title_verdict(self):
        ctx = self.ctx(self.site(), {"title_suffix": " | Acme", "target_queries": {"/guides/md/": "export notes markdown"}})
        data = queries.review(ctx, queries.read_queries(ctx.site.root / "q.csv"))
        close = {r["query"]: r for r in data["close"]}
        self.assertEqual(close["export notes markdown"]["match"], "target")
        self.assertEqual(close["export notes markdown"]["title_problems"], [])
        self.assertEqual(close["markdown export guide notes"]["match"], "target")
        self.assertIsNone(close["acme notes login"]["guide"])
        self.assertEqual([r["query"] for r in data["far"]], ["encrypt vault"])

    def test_close_queries_come_by_missed_clicks_not_position(self):
        ctx = self.ctx(self.site())
        data = queries.review(ctx, queries.read_queries(ctx.site.root / "q.csv"))
        self.assertEqual([r["query"] for r in data["close"]],
                         ["export notes markdown", "markdown export guide notes", "acme notes login"])
        rows = [{"query": q, "clicks": c, "impressions": i, "position": p}
                for q, c, i, p in (("near", 9, 10, 1.0), ("missed", 2, 500, 9.0), ("tie b", 0, 5, 8.0), ("tie a", 0, 5, 3.0))]
        self.assertEqual([r["query"] for r in queries.review(ctx, rows)["close"]], ["missed", "tie a", "tie b", "near"])
        self.assertIn("a title will not move them", queries.format_review(data))

    def test_also_queries_match_their_guide(self):
        cfg = {"title_suffix": " | Acme", "target_queries": {"_note": "ignored", "/guides/md": {"query": "export notes markdown",
                                                             "also": ["notes to md"], "source": "GSC"}}}
        ctx = self.ctx(self.site(), cfg)
        self.assertEqual(ctx.config["target_queries"], {"/guides/md/": "export notes markdown"})
        data = queries.review(ctx, [{"query": "notes to md file", "clicks": 0, "impressions": 5, "position": 4.0}])
        self.assertEqual((data["close"][0]["guide"], data["close"][0]["match"]), ("/guides/md/", "target"))

    def test_an_untargeted_query_is_paired_with_the_closest_title(self):
        ctx = self.ctx(self.site(), {"title_suffix": " | Acme"})
        data = queries.review(ctx, [{"query": "markdown notes export", "clicks": 0, "impressions": 5, "position": 9.0}])
        self.assertEqual((data["close"][0]["guide"], data["close"][0]["match"]), ("/guides/md/", "suggested"))

    def test_reads_the_zip_and_spanish_headers(self):
        root = self.site_dir({})
        with zipfile.ZipFile(root / "e.zip", "w") as z:
            z.writestr("Consultas.csv", "Consultas principales,Clics,Impresiones,CTR,Posición\nnotas,1,2,50%,\"3,5\"\n")
        self.assertEqual(queries.read_queries(root / "e.zip"),
                         [{"query": "notas", "clicks": 1, "impressions": 2, "position": 3.5}])

    def test_missing_columns_say_which(self):
        root = self.site_dir({"q.csv": "a,b\n1,2\n"})
        with self.assertRaisesRegex(ValueError, "expected query"):
            queries.read_queries(root / "q.csv")

    def test_cli_queries_and_entity(self):
        root = self.site_dir({**self.site(), "geo.json": '{"site": {"url": "https://example.com"}, "entities": ["markdown"]}'})
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["queries", str(root), str(root / "q.csv")]), 0)
            self.assertEqual(cli.main(["inventory", str(root), "--entity", "markdown"]), 0)
        self.assertIn("Queries at position 15 or better: 3, most missed clicks first", out.getvalue())
        self.assertIn("/guides/md/  'Export notes to Markdown | Acme'", out.getvalue())
        self.assertNotIn("/guides/long/", out.getvalue().split("Below position")[1])


    def test_entity_with_several_words_or_a_slug_finds_its_page(self):
        root = self.site_dir({"guides/setup/index.html": "<title>Using Basic Memory with your notes</title><h1>Basic Memory setup</h1><p>x</p>",
                              "guides/other/index.html": "<title>Export notes</title><h1>Export</h1><p>x</p>",
                              "geo.json": '{"site": {"url": "https://example.com"}}'})
        for entity in ("Basic Memory", "basic-memory"):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cli.main(["inventory", str(root), "--entity", entity]), 0)
            self.assertIn("/guides/setup/", out.getvalue(), entity)
            self.assertNotIn("/guides/other/", out.getvalue(), entity)

class Relevance(SiteCase, unittest.TestCase):
    def test_cli_relevance(self):
        root = self.site_dir({"geo.json": '{"panel": {"relevance_terms": ["memory"]}}',
                              "links.csv": "url,title\nhttps://a.test/x,AI memory\n"})
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["panel", "--config", str(root / "geo.json"), "relevance", str(root / "links.csv")])
        self.assertEqual((code, out.getvalue().strip()), (0, "0.33  https://a.test/x  (memory)"))

    def test_scores_by_category_terms_in_title_and_url(self):
        rows = [{"url": "https://a.test/ai-memory-tools", "title": "Best MCP memory servers"},
                {"url": "https://b.test/recipes", "title": "Pasta"}]
        got = panel.relevance(rows, ["memory", "mcp", "ai"])
        self.assertEqual(got[0], (1.0, "https://a.test/ai-memory-tools", ["memory", "mcp", "ai"]))
        self.assertEqual(got[1], (0.0, "https://b.test/recipes", []))


class Series(SiteCase, unittest.TestCase):
    HEAD = "date,engine,prompt_id,variant,repetition,prompt,mentions,cites\n"

    def test_summary_reads_several_weeks_as_one_series(self):
        root = self.site_dir({"geo.json": "{}", "w1.csv": self.HEAD + "2026-12-01,claude,1,base,1,q,0,0\n",
                              "w2.csv": self.HEAD + "2026-12-08,claude,1,base,1,q,1,0\n"})
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["panel", "--config", str(root / "geo.json"), "summary", str(root / "w1.csv"), str(root / "w2.csv")])
        self.assertEqual(code, 0)
        self.assertIn("2026-12-01", out.getvalue())
        self.assertIn("2026-12-08", out.getvalue())

    def test_collect_takes_one_file(self):
        root = self.site_dir({"geo.json": "{}", "a.csv": self.HEAD, "b.csv": self.HEAD})
        with redirect_stdout(io.StringIO()):
            code = cli.main(["panel", "--config", str(root / "geo.json"), "collect", str(root / "a.csv"), str(root / "b.csv")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
