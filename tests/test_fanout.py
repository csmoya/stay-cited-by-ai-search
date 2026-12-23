import unittest

from geo_harness import fanout
from tests.helpers import SiteCase, guide


def row(queries, pid="1", prompt="How to export notes?", retrieved="", variant="base"):
    return {"date": "2026-12-01", "engine": "claude", "prompt_id": pid, "variant": variant, "prompt": prompt,
            "queries": queries, "retrieved": retrieved}


class Groups(unittest.TestCase):
    def test_meaning_drops_plurals_years_and_stopwords(self):
        self.assertEqual(fanout.meaning("The best apps for notes 2026"), {"best", "app", "note"})
        self.assertEqual(fanout.meaning("wireless gas"), {"wireless", "gas"})

    def test_wordings_of_one_search_are_one_group_counted_once_per_answer(self):
        groups = fanout.group([["export notes markdown", "exporting pricing plans"], ["export note to markdown 2026"],
                               ["markdown export notes app", "export notes markdown"]])
        self.assertEqual([(g["answers"], len(g["wordings"])) for g in groups], [(3, 3), (1, 1)])
        self.assertEqual(groups[0]["words"], {"export", "note", "markdown"})  # "app" is of one wording only

    def test_searches_without_words_are_skipped(self):
        self.assertEqual(fanout.group([["2026"], ["the"]]), [])


class Review(SiteCase, unittest.TestCase):
    def data(self, rows, body="Choose Export to save your notes as Markdown.", config=None):
        ctx = self.ctx({"guides/a/index.html": guide(body, title="Export your notes"),
                        "guides/b/index.html": guide("Prices.", title="Pricing plans")}, config)
        return fanout.review(ctx, rows)

    def test_repeated_search_against_title_and_paragraph(self):
        q = self.data([row("export notes markdown"), row("export notes markdown;rare thing")])[0]
        self.assertEqual((q["page"], q["seen_once"], len(q["groups"])), ("/guides/a/", 1, 1))
        self.assertEqual(q["groups"][0]["title_lacks"], ["markdown"])
        self.assertTrue(q["groups"][0]["covered"])

    def test_uncovered(self):
        rows = [row("export notes offline backup"), row("export notes offline backup")]
        g = self.data(rows, body="Nothing here.")[0]["groups"][0]
        self.assertFalse(g["covered"])
        self.assertIn("backup", g["paragraph_lacks"])
        self.assertIn("does not say", fanout.format_review(self.data(rows, body="Nothing here.")))

    def test_the_page_is_the_expected_one_then_the_one_the_searches_found(self):
        found = [row("x y", retrieved="https://example.com/guides/b/;https://z.example/")] * 2
        self.assertEqual(self.data(found)[0]["match"], "retrieved")
        self.assertEqual(self.data(found)[0]["page"], "/guides/b/")
        cfg = {"panel": {"prompts": [{"id": 1, "prompt": "q", "expected_page": "/guides/a/"}]}}
        self.assertEqual(self.data(found, config=cfg)[0]["page"], "/guides/a/")

    def test_a_found_url_that_is_not_in_the_build_is_not_the_page(self):
        q = self.data([row("x y", prompt="zebra?", retrieved="https://example.com/guides/gone/")])[0]
        self.assertIsNone(q["page"])

    def test_no_page_brand_questions_and_nothing_recorded(self):
        data = self.data([row("zebra", prompt="zebra?"), row("acme", pid="b", variant="brand")])
        self.assertEqual([(q["prompt_id"], q["page"]) for q in data], [("1", None)])
        self.assertIn("none of yours", fanout.format_review(data))
        self.assertIn("No searches recorded", fanout.format_review(self.data([row("")])))


if __name__ == "__main__":
    unittest.main()
