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
        self.assertIn("a title will not move them", queries.format_review(data))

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
        self.assertIn("Queries at position 15 or better: 3", out.getvalue())
        self.assertIn("/guides/md/  'Export notes to Markdown | Acme'", out.getvalue())
        self.assertNotIn("/guides/long/", out.getvalue().split("Below position")[1])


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


if __name__ == "__main__":
    unittest.main()
