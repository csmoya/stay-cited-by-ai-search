import json
import unittest

from geo_harness.checks import cannibalization as cb
from tests.helpers import SiteCase, page

FILLER = [f"guides/filler{i}/index.html" for i in range(4)]


def site(titles):
    files = {f"guides/{slug}/index.html": page(title=t, h1=t) for slug, t in titles.items()}
    unrelated = ["Recover deleted files", "Keyboard shortcuts", "Import from paper", "Share a folder"]
    files.update({f: page(title=t, h1=t) for f, t in zip(FILLER, unrelated)})
    return files


class Cannibalization(SiteCase, unittest.TestCase):
    def levels(self, ctx):
        return [(lvl, a, b) for lvl, a, b, _ in cb.clashes(ctx)]

    def test_near_duplicates_block(self):
        ctx = self.ctx(site({"a": "Export notes to Markdown", "b": "Export notes as Markdown files"}))
        self.assertEqual(self.levels(ctx), [("block", "/guides/a/", "/guides/b/")])

    def test_unrelated_pages_do_not_clash(self):
        ctx = self.ctx(site({"a": "Export notes to Markdown", "b": "Encrypt your vault"}))
        self.assertEqual(cb.clashes(ctx), [])

    def test_same_target_query_blocks_even_across_entities(self):
        cfg = {"target_queries": {"/guides/a/": "note sync", "/guides/b/": "Note Sync"}, "entities": ["dropbox", "icloud"]}
        ctx = self.ctx(site({"a": "Dropbox setup", "b": "iCloud setup"}), cfg)
        self.assertIn("same target query", cb.clashes(ctx)[0][3])

    def test_different_entities_do_not_compete(self):
        cfg = {"entities": ["dropbox", "icloud"]}
        ctx = self.ctx(site({"a": "See what Dropbox keeps of your notes", "b": "See what iCloud keeps of your notes"}), cfg)
        self.assertEqual(cb.clashes(ctx), [])

    def test_generic_page_competes_with_entity_page(self):
        cfg = {"entities": ["dropbox"]}
        ctx = self.ctx(site({"a": "Sync conflicts explained", "b": "Sync conflicts explained in Dropbox"}), cfg)
        self.assertEqual(len(cb.clashes(ctx)), 1)

    def test_different_languages_do_not_compete(self):
        cfg = {"guides": [{"prefix": "/guides/", "lang": "en"}, {"prefix": "/guias/", "lang": "es"}]}
        files = site({"a": "Markdown export"})
        files["guias/a/index.html"] = page(title="Markdown export", h1="Markdown export")
        self.assertEqual(cb.clashes(self.ctx(files, cfg)), [])

    def test_same_leading_question_blocks(self):
        ctx = self.ctx(site({"a": "Does the app keep history? A full answer",
                             "b": "Does the app keep history? What the logs show"}))
        hits = cb.clashes(ctx)
        self.assertEqual(hits[0][0], "block")
        self.assertIn("leading question", hits[0][3])

    def test_reviewed_pair_is_silenced(self):
        cfg = {"reviewed_pairs": [{"pair": ["/guides/a/", "/guides/b/"], "why": "different intent"}]}
        ctx = self.ctx(site({"a": "Export notes to Markdown", "b": "Export notes as Markdown files"}), cfg)
        self.assertEqual(cb.clashes(ctx), [])

    def test_block_threshold_is_inclusive(self):
        files = site({"a": "Export notes to Markdown", "b": "Export notes as Markdown files"})
        ctx = self.ctx(files)
        comp = cb.Comparator(cb.candidates(ctx), set(), 0.45, 0.25)
        s = comp.similarity("/guides/a/", "/guides/b/")
        ctx = self.ctx(files, {"rules": {"T2": {"level": "warn", "block_at": s, "warn_at": 0.1}}})
        self.assertEqual(cb.clashes(ctx)[0][0], "block")
        ctx = self.ctx(files, {"rules": {"T2": {"level": "warn", "block_at": s + 0.001, "warn_at": 0.1}}})
        self.assertEqual(cb.clashes(ctx)[0][0], "warn")

    def test_warn_band_is_advisory(self):
        cfg = {"rules": {"T2": {"level": "block", "block_at": 0.99, "warn_at": 0.1}}}
        ctx = self.ctx(site({"a": "Export notes to Markdown", "b": "Export notes as Markdown files"}), cfg)
        issues = cb.cannibalization(ctx)
        self.assertTrue(issues[0].advisory)

    def test_new_paths_only_compare_the_new_page(self):
        files = site({"a": "Export notes to Markdown", "b": "Export notes as Markdown files", "c": "Encrypt your vault"})
        ctx = self.ctx(files, new=["/guides/c/"])
        self.assertEqual(cb.clashes(ctx), [])

    def test_leading_question(self):
        self.assertEqual(cb.leading_question("¿Does it sync? Yes"), "sync")


if __name__ == "__main__":
    unittest.main()

    def test_a_planned_page_clashes_before_it_is_published(self):
        files = site({"a": "Export notes to Markdown"})
        files["planned.json"] = json.dumps([{"path": "/guides/b/", "title": "Export notes as Markdown files"},
                                            {"path": "/guides/a/", "title": "Already published wins"},
                                            {"path": "/blog/x/", "title": "Not a guide: ignored"}])
        ctx = self.ctx(files, {"planned": "planned.json"})
        self.assertEqual(self.levels(ctx), [("block", "/guides/a/", "/guides/b/")])
        self.assertEqual(cb.candidates(ctx)["/guides/a/"].title, "Export notes to Markdown")

    def test_a_planned_entry_without_a_title_is_an_error(self):
        files = site({"a": "Export notes to Markdown"})
        files["planned.json"] = json.dumps([{"path": "/guides/b/"}])
        with self.assertRaisesRegex(ValueError, "planned entries"):
            cb.clashes(self.ctx(files, {"planned": "planned.json"}))
