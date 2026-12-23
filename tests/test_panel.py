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


class Modes(unittest.TestCase):
    def test_the_two_ways_of_asking_are_never_averaged(self):
        rows = [row(), dict(row(mentions="0"), asked="plain"), dict(row(), asked="sources")]
        self.assertEqual([(s["asked"], s["mentions"], s["n"]) for s in panel.summary(rows)], [("plain", 0, 1), ("sources", 2, 2)])
        out = panel.format_summary(rows)
        self.assertLess(out.index("Asked for the sources"), out.index("Asked as a person would"))
        self.assertNotIn("Asked", panel.format_summary(rows[:1]))

    def test_same_question_in_both_modes_is_two_observations(self):
        a = dict(row(), prompt_id="1", repetition="1")
        self.assertEqual(len(panel.unique_observations([a, dict(a, asked="plain", mentions="0")])), 2)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            panel.unique_observations([a, dict(a, asked="sources", mentions="0")])

    def test_url_report_and_plan_keep_the_modes_apart(self):
        from geo_harness import plan
        a = dict(row(), prompt_id="1", repetition="1", prompt="q")
        rows = [a, dict(a, asked="plain", date="2026-11-01")]
        cfg = dict(CFG, own_domains=[])
        same_day = [a, dict(a, asked="plain")]
        self.assertEqual({r["asked"] for r in panel.url_report(same_day, cfg, "https://example.com")}, {"sources", "plain"})
        self.assertEqual(len(plan.latest(rows)), 2)  # the plain answer is older, and still the latest of its kind

    def test_template_of_both_modes(self):
        rows = panel.template(CFG, ["a"], 2, ["base"], asked=["sources", "plain"])
        self.assertEqual([r["asked"] for r in rows[:4]], ["sources", "sources", "plain", "plain"])
        with self.assertRaises(ValueError):
            panel.template(CFG, ["a"], 1, ["base"], asked=["loud"])

    def test_labels(self):
        for bad in ({"asked": "loud"}, {"searched": "yes"}, {"searched": "0", "queries": "x"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                panel.check_labels(2, bad)


class Changes(unittest.TestCase):
    def rows(self, before, after, n=10):
        return [dict(row(date=d, mentions="1" if i < k else "0"), prompt_id="1", repetition=str(i))
                for d, k in (("2026-11-01", before), ("2026-12-15", after)) for i in range(n)]

    def test_verdicts(self):
        for before, after, verdict in ((0, 10, "up"), (10, 0, "down"), (4, 6, "no clear change")):
            with self.subTest(verdict=verdict):
                rows = self.rows(before, after)
                self.assertEqual(panel.changes(rows)[0]["mentions"]["change"], verdict)
                self.assertIn(f"mentions {before}/10 -> {after}/10: {verdict}", panel.format_summary(rows))

    def test_only_questions_asked_on_both_dates(self):
        rows = self.rows(0, 0) + [dict(row(date="2026-12-15"), prompt_id="new", repetition="1")]
        self.assertEqual(panel.changes(rows)[0]["mentions"]["after"], (0, 10))
        self.assertEqual(panel.changes([r for r in rows if r["date"] == "2026-11-01"]), [])

    def test_dates_with_no_question_in_common_are_not_compared(self):
        self.assertEqual(panel.changes([dict(row(), prompt_id="1"), dict(row(date="2026-12-15"), prompt_id="2")]), [])

    def test_few_repetitions_say_what_a_zero_is_worth(self):
        three, eight = ([dict(row(mentions="0"), prompt_id="1", repetition=str(i)) for i in range(n)] for n in (3, 8))
        self.assertIn("3 of 3 still fits appearing in up to 56%", panel.format_summary(three))
        self.assertNotIn("still fits", panel.format_summary(eight))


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
