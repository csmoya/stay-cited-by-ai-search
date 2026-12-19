import datetime
import unittest

from geo_harness import panel

CFG = {"engines": ["a", "b"], "personas": {"student": "I am a student. "},
       "prompts": [{"id": 1, "prompt": "best notes app"}, {"id": 2, "prompt": "export notes"}],
       "brand_prompts": [{"id": "b1", "prompt": "What is Acme?"}]}


def row(engine="a", variant="base", mentions="1", cites="0", brands="", sources="", accuracy="", date="2026-12-01"):
    return {"date": date, "engine": engine, "variant": variant, "mentions": mentions, "cites": cites,
            "brands": brands, "sources": sources, "accuracy": accuracy}


class Wilson(unittest.TestCase):
    def test_known_value(self):
        lo, hi = panel.wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)

    def test_edges(self):
        self.assertEqual(panel.wilson(0, 0), (0.0, 1.0))
        lo, hi = panel.wilson(0, 20)
        self.assertEqual(lo, 0.0)
        self.assertLess(hi, 0.2)
        lo, hi = panel.wilson(20, 20)
        self.assertEqual(hi, 1.0)
        self.assertGreater(lo, 0.8)

    def test_interval_narrows_with_n(self):
        a, b = panel.wilson(3, 10), panel.wilson(30, 100)
        self.assertLess(b[1] - b[0], a[1] - a[0])


class Template(unittest.TestCase):
    def test_shape(self):
        rows = panel.template(CFG, ["a", "b"], 3, ["base", "brand", "student"], datetime.date(2026, 1, 5))
        self.assertEqual(len(rows), (2 + 1 + 2) * 2 * 3)
        self.assertEqual(set(rows[0]), set(panel.COLUMNS))
        self.assertEqual(rows[0]["date"], "2026-01-05")
        persona = [r for r in rows if r["variant"] == "student"]
        self.assertTrue(persona[0]["prompt"].startswith("I am a student. "))

    def test_unknown_variant(self):
        with self.assertRaises(ValueError):
            panel.template(CFG, ["a"], 1, ["lawyer"])


class Summary(unittest.TestCase):
    def test_groups_rates_and_accuracy(self):
        rows = [row(), row(mentions="0"), row(variant="brand", accuracy="confused"), row(engine="b", cites="1")]
        out = {(s["engine"], s["variant"]): s for s in panel.summary(rows)}
        self.assertEqual(out[("a", "base")]["n"], 2)
        self.assertEqual(out[("a", "base")]["mentions"], 1)
        self.assertEqual(out[("a", "brand")]["accuracy"], {"confused": 1})
        self.assertEqual(out[("b", "base")]["cites"], 1)

    def test_answered_drops_blank_rows(self):
        self.assertEqual(len(panel.answered([row(), row(mentions="", cites="")])), 1)

    def test_sources_counted_once_per_answer_and_own_domain_excluded(self):
        rows = [row(sources="https://www.wiki.test/a;https://wiki.test/b;https://example.com/x"),
                row(sources="http://forum.test/t?id=1;https://wiki.test")]
        self.assertEqual(panel.cited_sources(rows, ["example.com"]), [("wiki.test", 2), ("forum.test", 1)])

    def test_series_days_and_warning(self):
        rows = [row(date="2026-11-01"), row(date="2026-11-15")]
        self.assertEqual(panel.series_days(rows), 14)
        self.assertIn("do not judge", panel.format_summary(rows))
        rows.append(row(date="2026-12-01"))
        self.assertNotIn("do not judge", panel.format_summary(rows))


class Authority(unittest.TestCase):
    def test_gap_uses_latest_date(self):
        rows = [{"date": "2026-11-01", "domain": "me", "score": "90", "role": "own"},
                {"date": "2026-12-01", "domain": "me", "score": "20", "role": "own"},
                {"date": "2026-12-01", "domain": "x", "score": "40", "role": "leader"},
                {"date": "2026-12-01", "domain": "y", "score": "10", "role": "leader"},
                {"date": "2026-12-01", "domain": "z", "score": "60", "role": "leader"}]
        gap = panel.authority_gap(rows)
        self.assertEqual((gap["own"], gap["median_leaders"], gap["min_leaders"], gap["below"]), (20, 40, 10, 2))

    def test_needs_both_roles(self):
        self.assertIsNone(panel.authority_gap([{"date": "2026-12-01", "score": "1", "role": "own"}]))
        self.assertIsNone(panel.authority_gap([]))


if __name__ == "__main__":
    unittest.main()


class PageTypes(unittest.TestCase):
    def test_page_type_reads_stores_and_leaves_docs_and_blogs_alone(self):
        from geo_harness.panel import page_type
        cases = {
            "https://shop.example/products/trail-runner-2": "product",
            "https://shop.example/es/products/zapatilla": "product",
            "https://www.amazon.com/Trail/dp/B0C1234567": "product",
            "https://articulo.mercadolibre.com.ar/MLA-1234567-zapatillas": "product",
            "https://www.target.com/p/trail/-/A-1": "product",
            "https://shop.example/collections/best-sellers": "collection",
            "https://tienda.example/categoria/zapatillas": "collection",
            "https://shop.example/collections/": "collection",
            "https://shop.example/shop": "collection",
            "https://example.com/docs/products/create": "article",
            "https://example.com/blog/category/news": "article",
            "https://help.example.com/en/collections/1-start": "article",
            "https://newsletter.example/p/best-shoes": "listicle",
            "https://www.reddit.com/r/notes/comments/1": "forum",
            "https://youtu.be/abc": "video",
            "https://en.wikipedia.org/wiki/Note-taking": "reference",
            "https://www.g2.com/products/x/reviews": "review-site",
            "https://preview.example.com/pricing": "pricing",
            "https://notreddit.com/pricing": "pricing",
            "https://notes-review.example/x": "review-site",
            "https://wwwhatsnew.com/2026/07/30/como-cambiar-chatgpt-claude": "article",
            "https://pasqualepillitteri.it/es/news/964/obsidian": "article",
            "https://mcpservers.org/servers/purmemo-ai/purmemo-mcp": "directory",
            "https://glama.ai/mcp/servers/bdbqgf79kr": "directory",
            "https://chromewebstore.google.com/detail/aichatclip/plllaccbcjgjfaejlmbmkmdeiilbocln": "directory",
            "https://enterprisedna.co/directories/mcp/mnemoverse": "directory",
            "https://raw.githubusercontent.com/omelas-tech/brain/HEAD/README.md": "code",
            "https://arxiv.org/html/2604.23878": "paper",
            "https://aclanthology.org/2026.findings-acl.127.pdf": "paper",
            "https://dev.to/digitalsith/build-your-ai-second-brain": "article",
            "https://hackernoon.com/lang/es/ai-coding-tip-020": "article",
            "https://developer.example.com/docs/x": "article",
            "https://acme.io/vs/zeta": "comparison",
            "https://acme.io/pricing": "pricing",
            "https://acme.io/": "home",
            "acme.io/about": "page",
        }
        for url, kind in cases.items():
            with self.subTest(url=url):
                self.assertEqual(page_type(url), kind)

    def test_cited_page_types_count_once_per_answer(self):
        from geo_harness.panel import cited_page_types
        rows = [{"sources": "https://a.com/products/x; https://b.com/products/y; https://c.com/blog/z"},
                {"sources": "https://a.com/products/x"}, {"sources": ""}]
        self.assertEqual(cited_page_types(rows), [("product", 2), ("article", 1)])
