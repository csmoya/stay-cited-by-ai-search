import contextlib
import io
import json
import unittest
import zipfile

from geo_harness import cli
from geo_harness.checks import pages
from geo_harness.exports import read_metrics
from geo_harness.extract import extract
from geo_harness.internal_links import format_suggestions, suggest
from tests.helpers import WORDS, SiteCase, article, guide, page


def seen(position=9.0, impressions=100):
    return {"clicks": 0, "impressions": impressions, "position": position}


def prose(text, title="Guide", answer="Short answer here."):
    return page(title=title, h1=None, jsonld=[article()],
                body=f'<article><h1>{title}</h1><p>{answer}</p>{text}</article>')


class Suggest(SiteCase, unittest.TestCase):
    """One target, /guides/vault/, about encrypting a vault. Each test changes one thing."""
    TARGET = {"guides/vault/index.html": prose("<p>All about vault encryption here.</p>", "Vault encryption")}

    def run_on(self, others, config=None, metrics=None, frozen=None, near=20, queries=()):
        files = {**self.TARGET, **{f"{path}/index.html": html for path, html in others.items()}}
        data = suggest(self.ctx(files, config), metrics or {"/guides/vault/": seen()}, frozen or {}, near, queries)
        return {g["guide"]: g for g in data}

    def sources(self, others, **kw):
        return [(r["source"], r["anchor"]) for r in self.run_on(others, **kw)["/guides/vault/"]["suggestions"]]

    def test_finds_an_unlinked_phrase_and_keeps_its_spelling(self):
        got = self.run_on({"guides/a": prose("<p>First one. Turn on <b>Vault</b> Encryption in Settings.</p>")})["/guides/vault/"]
        self.assertEqual(got["suggestions"], [{"source": "/guides/a/", "anchor": "Vault Encryption", "impressions": 0, "searched": 0,
                                               "sentence": "Turn on Vault Encryption in Settings", "frozen": None}])

    def test_places_where_a_link_does_not_belong(self):
        for name, html in {
            "already linked": prose('<p>Use <a href="/guides/vault">this</a>. About vault encryption today.</p>'),
            "opening paragraph": prose("<p>x</p>", answer="Turn on vault encryption in Settings."),
            "heading": prose("<ul><li><h3>Turn on vault encryption now</h3>Text</li></ul><h2>On vault encryption today</h2>"),
            "label": prose("<ul><li><strong>Vault encryption</strong></li></ul>"),
            "inside another link": prose('<p>See <a href="/x/">the vault encryption page</a> for more.</p>'),
            "across another link": prose('<p>Open the vault <a href="/x/">menu</a> encryption is there.</p>'),
            "across a comma": prose("<p>Pick a vault, encryption comes later.</p>"),
            "menu": prose("<nav><ul><li>All about vault encryption here</li></ul></nav>"),
            "not an article": page(body="<main><p>All about vault encryption here.</p></main>"),
        }.items():
            path = "pages/a" if name == "not an article" else "guides/a"
            with self.subTest(name):
                self.assertEqual(self.sources({path: html}), [])

    def test_only_the_same_language_and_only_sources_that_count(self):
        text = prose("<p>All about vault encryption here.</p>")
        cfg = {"guides": [{"prefix": "/guides/", "lang": "en"}, {"prefix": "/guias/", "lang": "es"}],
               "rules": {"R13": {"exclude_sources": ["/guides/news/"]}}, "target_queries": {"/guides/vault/": "vault encryption"}}
        self.assertEqual(self.sources({"guias/a": text, "guides/news/a": text, "guides/b": text}, config=cfg),
                         [("/guides/b/", "vault encryption")])

    def test_a_phrase_in_the_target_query_of_another_guide_belongs_to_it(self):
        others = {"guides/a": prose("<p>All about vault encryption here.</p>"), "guides/owner": prose("<p>x</p>", "Lock it")}
        cfg = {"target_queries": {"/guides/owner/": "vault encryption settings"}}
        got = self.run_on(others, cfg, {"/guides/vault/": seen(), "/guides/owner/": seen()})
        self.assertEqual(got["/guides/vault/"]["suggestions"], [])
        self.assertEqual({r["source"] for r in got["/guides/owner/"]["suggestions"]}, {"/guides/a/", "/guides/vault/"})

    def test_also_queries_count_and_a_query_two_guides_target_is_nobodys(self):
        others = {"guides/a": prose("<p>Then lock files at night.</p>"), "guides/b": prose("<p>x</p>", "Other thing")}
        mine = {"/guides/vault/": {"query": "vault encryption", "also": ["lock files"]}}
        self.assertEqual(self.sources(others, config={"target_queries": mine}), [("/guides/a/", "lock files")])
        both = {**mine, "/guides/b/": "lock files"}
        self.assertEqual(self.sources(others, config={"target_queries": both}), [])

    def test_a_phrase_two_titles_share_is_left_out(self):
        others = {"guides/a": prose("<p>All about vault encryption here.</p>"),
                  **{f"guides/{i}": prose("<p>x</p>", f"Topic {i}") for i in range(8)}}
        self.assertEqual(self.sources(others), [("/guides/a/", "vault encryption")])
        others["guides/b"] = prose("<p>x</p>", "Vault encryption on a phone")
        self.assertEqual(self.sources(others), [])

    def test_words_every_guide_uses_need_a_target_query(self):
        others = {f"guides/{s}": prose("<p>All about vault encryption here.</p>") for s in "abcd"}
        self.assertEqual(self.sources(others), [])
        self.assertEqual(len(self.sources(others, config={"target_queries": {"/guides/vault/": "vault encryption"}})), 4)

    def test_filler_and_numbers_are_not_meaning(self):
        title = "Step by step: what happens when it breaks in 2026"
        files = {"guides/same/index.html": prose("<p>x</p>", title),
                 "guides/a/index.html": prose("<p>Go step by step. This is what happens when it breaks in 2026 again.</p>")}
        got = suggest(self.ctx(files), {"/guides/same/": seen()}, {})
        self.assertEqual(got[0]["suggestions"], [])

    def test_the_longest_phrase_wins(self):
        target = {"target_queries": {"/guides/vault/": "vault encryption recovery kit"}}
        text = "<p>Here is vault encryption again. Print the vault encryption recovery kit today.</p>"
        self.assertEqual(self.sources({"guides/a": prose(text)}, config=target), [("/guides/a/", "vault encryption recovery kit")])

    def test_position_band_is_inclusive_and_most_seen_first(self):
        others = {f"guides/{s}": prose("<p>x</p>") for s in "abcd"}
        metrics = {"/guides/vault/": seen(4, 10), "/guides/a/": seen(3.9), "/guides/b/": seen(20, 50), "/guides/c/": seen(20.1),
                   "/other/": seen(9)}
        self.assertEqual(list(self.run_on(others, metrics=metrics)), ["/guides/b/", "/guides/vault/"])
        self.assertEqual(list(self.run_on(others, metrics=metrics, near=21)), ["/guides/c/", "/guides/b/", "/guides/vault/"])

    def test_sources_most_seen_first_and_frozen_pages_say_so(self):
        text = "<p>All about vault encryption here.</p>"
        cfg = {"target_queries": {"/guides/vault/": "vault encryption"}}
        metrics = {"/guides/vault/": seen(), "/guides/b/": seen(50, 7)}
        got = self.run_on({"guides/a": prose(text), "guides/b": prose(text)}, cfg, metrics, {"/guides/b/": "a control", "/guides/vault/": "busy"})
        rows = got["/guides/vault/"]["suggestions"]
        self.assertEqual([(r["source"], r["impressions"], r["frozen"]) for r in rows],
                         [("/guides/b/", 7, "a control"), ("/guides/a/", 0, None)])
        text = format_suggestions(list(got.values()))
        self.assertIn("(frozen: a control)", text)
        self.assertIn("frozen, leave it for now: busy", text)

    def test_a_sentence_about_another_product_is_left_out(self):
        cfg = {"entities": ["Dropbox", "iCloud"], "target_queries": {"/guides/vault/": "dropbox vault encryption"}}
        page_about = lambda title, text: {"guides/a": prose(f"<p>{text}</p>", title)}
        for title, text, kept in [
            ("Guide", "Turn on vault encryption in iCloud today.", False),
            ("Guide", "Turn on vault encryption in Dropbox or iCloud today.", True),
            ("Guide", "Turn on vault encryption today.", True),             # nobody named: it may fit
            ("Sync with iCloud", "Turn on vault encryption today.", False),  # the page says which product it is about
            ("Sync with iCloud", "Turn on vault encryption in Dropbox today.", True),  # the sentence wins over its page
            ("Guide", "Turn on vault encryption in iCloudy today.", True),  # whole words only
        ]:
            with self.subTest(title=title, text=text):
                got = self.run_on(page_about(title, text), cfg)["/guides/vault/"]
                self.assertEqual((len(got["suggestions"]), got["other_product"]), (int(kept), int(not kept)))
        neutral = {**cfg, "target_queries": {"/guides/vault/": "vault encryption"}}
        self.assertEqual(len(self.sources(page_about("Guide", "Turn on vault encryption in iCloud today."), config=neutral)), 1)

    def test_a_shorter_phrase_about_the_right_product_is_used(self):
        cfg = {"entities": ["dropbox", "icloud"], "target_queries": {"/guides/vault/": "dropbox vault encryption"}}
        text = "<p>In iCloud, vault encryption is off. In Dropbox the dropbox vault is on.</p>"
        long_first = "<p>With iCloud use vault encryption keys. In Dropbox the dropbox vault is on.</p>"
        for html in (text, long_first):
            self.assertEqual(self.sources({"guides/a": prose(html)}, config=cfg), [("/guides/a/", "dropbox vault")])

    def test_the_text_says_how_many_were_left_out(self):
        cfg = {"entities": ["dropbox", "icloud"], "target_queries": {"/guides/vault/": "dropbox vault encryption"}}
        got = self.run_on({"guides/a": prose("<p>Turn on vault encryption in iCloud.</p>")}, cfg)
        self.assertIn("Left out: 1 sentence(s) about another product.", format_suggestions(list(got.values())))

    def test_exported_queries_add_phrases_only_to_the_guide_they_target(self):
        others = {"guides/a": prose("<p>Then print the recovery kit tonight.</p>")}
        asked = [{"query": "vault encryption recovery kit", "clicks": 0, "impressions": 7, "position": 9.0}]
        cfg = {"target_queries": {"/guides/vault/": "vault encryption"}}
        self.assertEqual(self.sources(others, config=cfg), [])
        self.assertEqual(self.sources(others, config=cfg, queries=asked), [("/guides/a/", "recovery kit")])
        self.assertEqual(self.sources(others, queries=asked), [])  # paired by title words: a guess
        self.assertEqual(self.sources(others, config=cfg, queries=[{**asked[0], "position": 21.0}]), [])

    def test_searched_phrases_come_first_and_the_rest_stay(self):
        cfg = {"target_queries": {"/guides/vault/": {"query": "vault encryption", "also": ["lock files"]}}}
        others = {"guides/a": prose("<p>All about vault encryption here.</p>"), "guides/b": prose("<p>Then lock files at night.</p>")}
        asked = [{"query": q, "clicks": 0, "impressions": n, "position": 40.0} for q, n in (("lock files", 3), ("how to lock files", 4))]
        got = self.run_on(others, cfg, queries=asked)
        self.assertEqual([(r["source"], r["searched"]) for r in got["/guides/vault/"]["suggestions"]], [("/guides/b/", 7), ("/guides/a/", 0)])
        self.assertIn("[lock files] at night  (searched: 7 impressions)", format_suggestions(list(got.values())))

    def test_vague_links_are_listed_to_reword(self):
        got = self.run_on({"guides/a": prose('<p>Read <a href="/guides/vault/">this other guide</a> or <a href="/guides/vault/">how to encrypt</a>.</p>')})
        self.assertEqual((got["/guides/vault/"]["links"], got["/guides/vault/"]["vague"]),
                         (1, [{"source": "/guides/a/", "anchor": "this other guide"}]))
        self.assertIn("reword 'this other guide' in /guides/a/", format_suggestions(list(got.values())))

    def test_text_is_capped_and_says_what_it_leaves_out(self):
        text = prose("<p>All about vault encryption here.</p>")
        cfg = {"target_queries": {"/guides/vault/": "vault encryption"}}
        data = list(self.run_on({f"guides/{s}": text for s in "abcde"}, cfg).values())
        out = format_suggestions(data * 3, top=2)
        self.assertEqual(out.count("    from "), 6)
        self.assertIn("and 2 more (--format json)", out)
        self.assertIn("1 more guide(s) (--top 3)", out)

    def test_an_export_without_positions_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no position column"):
            suggest(self.ctx(self.TARGET), {"/guides/vault/": {"clicks": 0, "impressions": 1}}, {})


class VagueAnchors(SiteCase, unittest.TestCase):
    def messages(self, *anchors, config=None, new=()):
        files = {f"guides/{i}/index.html": prose(f'<p>See <a href="/guides/t/">{a}</a>. {WORDS}</p>') for i, a in enumerate(anchors)}
        files["guides/t/index.html"] = guide(WORDS)
        issues = pages.inbound_links(self.ctx(files, config, new=new))
        return [(i.message, i.advisory) for i in issues if i.message.startswith("/guides/t/")]

    def test_warns_only_when_no_link_says_what_the_guide_is(self):
        self.assertEqual(self.messages("This other guide", "«here»", new=["/guides/t/"]),
                         [("/guides/t/: no link to it says what it is about ('This other guide', '«here»')", True)])
        self.assertEqual(self.messages("here", "encrypt a vault"), [])

    def test_accents_images_and_config(self):
        self.assertEqual(len(self.messages("Aquí", "esta  otra guia")), 1)
        self.assertEqual(self.messages('<img src="x" alt="Encrypt a vault">', "here"), [])
        self.assertEqual(len(self.messages('<img src="x" alt="">', '<img src="x">')), 1)
        self.assertEqual(self.messages("here", "here", config={"rules": {"R13": {"generic_anchors": ["voir"]}}}), [])


class Blocks(unittest.TestCase):
    def test_nested_and_unclosed_blocks(self):
        html = "<main><ul><li>One<li><p>Two<br>lines <a href='/a/'>link</a> after</p>tail</ul><p>Three<p>Four</main><p>Out</p>"
        self.assertEqual([" ".join(b.split()) for b in extract(html).prose_blocks], ["One", "tail", "Two lines after", "Three", "Four"])


class PagesExport(SiteCase, unittest.TestCase):
    HEAD = "Páginas principales,Clics,Impresiones,CTR,Posición\n"

    def test_http_and_https_rows_of_one_page_add_up(self):
        root = self.site_dir({"p.csv": self.HEAD + 'https://example.com/a/,1,30,3%,"2,0"\nhttp://example.com/a/,0,10,0%,6\n'
                              "https://example.com/b/,0,0,0%,4\nhttp://example.com/b/,0,0,0%,8\n"})
        got = read_metrics(root / "p.csv", "pages", "https://example.com")
        self.assertEqual(got.get("/a/"), {"clicks": 1, "impressions": 40, "position": 3.0})
        self.assertEqual(got["/b/"]["position"], 6.0)

    def test_the_same_row_twice_is_still_an_error(self):
        root = self.site_dir({"p.csv": self.HEAD + "https://example.com/a/,1,30,3%,2\n" * 2})
        with self.assertRaisesRegex(ValueError, "duplicate page"):
            read_metrics(root / "p.csv", "pages", "https://example.com")

    def test_cli_reads_the_zip_and_respects_the_refresh_log(self):
        log = {"op": "register", "page": "/guides/x/", "date": "2026-12-01", "what": "", "words_before": 1, "controls": ["/guides/a/"]}
        root = self.site_dir({"guides/vault/index.html": prose("<p>x</p>", "Vault encryption"),
                              "guides/a/index.html": prose("<p>All about vault encryption here.</p>"),
                              "geo.json": '{"site": {"url": "https://example.com"}}', "refreshes.jsonl": json.dumps(log) + "\n"})
        with zipfile.ZipFile(root / "e.zip", "w") as z:
            z.writestr("Consultas.csv", "Consultas principales,Clics,Impresiones,CTR,Posición\nvault encryption,0,5,0%,\"9,0\"\n")
            z.writestr("Páginas.csv", self.HEAD + "https://example.com/guides/vault/,1,30,3%,9\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["links", str(root), str(root / "e.zip"), "--today", "2026-12-11", "--format", "json"]), 0)
            self.assertEqual(cli.main(["links", str(root), str(root / "e.zip"), "--near", "8"]), 0)
        with zipfile.ZipFile(root / "no-queries.zip", "w") as z:
            z.writestr("Pages.csv", self.HEAD + "https://example.com/guides/vault/,1,30,3%,9\n")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["links", str(root), str(root / "no-queries.zip")]), 0)
        self.assertIn("Going on without the queries", err.getvalue())
        data, _, text = out.getvalue().partition("\n]\n")
        self.assertEqual(json.loads(data + "]")[0]["suggestions"][0]["searched"], 5)
        self.assertIn("control of the refresh of /guides/x/", json.loads(data + "]")[0]["suggestions"][0]["frozen"])
        self.assertIn("Guides at position 4 to 8: 0.", text)


if __name__ == "__main__":
    unittest.main()
