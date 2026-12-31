import unittest

from geo_harness.checks import pages
from tests.helpers import WORDS, SiteCase, article, author_page, guide, page

SITEMAP = ("<urlset><url><loc>https://example.com/guides/a/</loc><lastmod>{}</lastmod></url>"
           "<url><loc>https://example.com/</loc><lastmod>2026-01-01</lastmod></url></urlset>")


class Snippets(SiteCase, unittest.TestCase):
    def test_each_opt_out_is_caught(self):
        for robots, body in (("nosnippet", ""), ("max-snippet:0", ""), ("index, max-snippet: 0", ""),
                             (None, "<div data-nosnippet>x</div>")):
            with self.subTest(robots=robots, body=body):
                self.assertEqual(len(pages.snippet_eligible(self.ctx({"index.html": page(robots=robots, body=body)}))), 1)

    def test_data_nosnippet_is_a_review_unless_configured_to_block(self):
        files = {"index.html": page(body="<div data-nosnippet>x</div>")}
        self.assertTrue(pages.snippet_eligible(self.ctx(files))[0].advisory)
        strict = self.ctx(files, {"rules": {"R9": {"level": "block", "data_nosnippet": "block"}}})
        self.assertFalse(pages.snippet_eligible(strict)[0].advisory)

    def test_limited_snippet_and_noindex_pages_pass(self):
        files = {"index.html": page(robots="max-snippet:50"), "x/index.html": page(robots="noindex, nosnippet")}
        self.assertEqual(pages.snippet_eligible(self.ctx(files)), [])


class Text(SiteCase, unittest.TestCase):
    def test_good_page_passes(self):
        self.assertEqual(pages.text_content(self.ctx({"index.html": page(body=f"<p>{WORDS}</p>")})), [])

    def test_no_h1_few_words_and_missing_alt(self):
        issues = pages.text_content(self.ctx({"index.html": page(h1=None, body='<p>short</p><img src="x">')}))
        msg = issues[0].message
        self.assertIn("no h1", msg)
        self.assertIn("words", msg)
        self.assertIn("1 img without alt", msg)

    def test_threshold_is_configurable_and_inclusive(self):
        body = "<p>" + " ".join(["w"] * 9) + "</p>"  # + 1 word in the h1 = 10
        ctx = self.ctx({"index.html": page(body=body, h1="Heading")}, {"rules": {"R10": {"level": "block", "min_words": 10}}})
        self.assertEqual(pages.text_content(ctx), [])

    def msg(self, html, config=None):
        return " | ".join(i.message for i in pages.text_content(self.ctx({"index.html": html}, config)))

    def test_menu_and_footer_do_not_fill_an_empty_page(self):
        html = page(body=f"<header>{WORDS}</header><nav>{WORDS}</nav><p>No items found.</p><footer>{WORDS}</footer>")
        self.assertIn("4 words of its own", self.msg(html))

    def test_header_inside_the_content_counts(self):
        self.assertEqual(self.msg(page(body=f"<main><header>{WORDS}</header></main>")), "")

    def test_empty_h1(self):
        self.assertIn("empty h1", self.msg(page(h1=None, body=f"<h1> </h1><p>{WORDS}</p>")))

    def test_h1_made_of_an_image_with_alt(self):
        self.assertEqual(self.msg(page(h1=None, body=f'<h1><img src="l.svg" alt="Acme"></h1><p>{WORDS}</p>')), "")

    def test_hidden_h1(self):
        for attr in ('style="display: none"', 'style="visibility:hidden"', "hidden", 'class="seo-title"'):
            with self.subTest(attr=attr):
                html = page(h1=None, body=f"<h1 {attr}>Title</h1><p>{WORDS}</p>")
                self.assertIn("h1 is hidden", self.msg(html, {"hidden_classes": ["seo-title"]}))
        self.assertIn("h1 is hidden", self.msg(page(h1=None, body=f"<div hidden><h1>T</h1></div><p>{WORDS}</p>")))

    def test_one_visible_h1_among_hidden_ones_is_enough_and_several_only_warn(self):
        html = page(h1=None, body=f"<h1 hidden>a</h1><h1>b</h1><p>{WORDS}</p>")
        issues = pages.text_content(self.ctx({"index.html": html}))
        self.assertEqual([(i.advisory, i.message) for i in issues], [(True, "/ (2 h1)")])

    def test_author_pages_are_left_to_r11(self):
        self.assertEqual(pages.text_content(self.ctx({"about/ada/index.html": page(body="short bio")})), [])
        ctx = self.ctx({"author/bo/index.html": page(body="bio"), "author/index.html": page(body="list")},
                       {"author": {"pages": "/author/"}})
        self.assertEqual([i.message.split()[0] for i in pages.text_content(ctx)], ["/author/"])

    def test_many_pages_are_retained(self):
        files = {f"p{i}/index.html": page(h1=None, body=WORDS) for i in range(8)}
        issues = pages.text_content(self.ctx(files))
        self.assertEqual({i.url for i in issues}, {f"/p{i}/" for i in range(8)})


ADA = {"about/ada/index.html": author_page()}


class Authorship(SiteCase, unittest.TestCase):
    def test_complete_article_passes(self):
        self.assertEqual(pages.authorship(self.ctx({**ADA, "guides/a/index.html": guide(WORDS)})), [])

    def test_pages_without_article_are_skipped(self):
        self.assertEqual(pages.authorship(self.ctx({"index.html": page(body=WORDS)})), [])

    def test_missing_jsonld_author(self):
        html = guide(WORDS, jsonld=article(author=False))
        self.assertIn("no author in JSON-LD", pages.authorship(self.ctx({**ADA, "guides/a/index.html": html}))[0].message)

    def test_author_list_with_id_is_fine(self):
        art = article(author=False)
        art["author"] = [{"@id": "https://example.com/#ada"}]
        self.assertEqual(pages.authorship(self.ctx({**ADA, "guides/a/index.html": guide(WORDS, jsonld=art)})), [])

    def test_name_not_visible_and_link_only_in_footer(self):
        html = page(body='<article><p>text</p></article><footer><a href="/about/ada/">about</a></footer>', jsonld=[article()])
        msg = pages.authorship(self.ctx({**ADA, "guides/a/index.html": html}))[0].message
        self.assertIn("author name not visible", msg)
        self.assertIn("no byline link", msg)

    def test_byline_in_the_header_or_an_aside_of_the_content_counts(self):
        by = '<p>By <a href="/about/ada/">Ada Park</a></p>'
        for body in (f"<article><aside>{by}</aside><p>{WORDS}</p></article>",
                     f"<main><header>{by}</header><p>{WORDS}</p></main>"):
            with self.subTest(body=body[:20]):
                html = page(body=body, jsonld=[article()])
                self.assertEqual(pages.authorship(self.ctx({**ADA, "guides/a/index.html": html})), [])

    def test_link_in_a_menu_a_sidebar_outside_or_an_ignored_block_is_not_a_byline(self):
        link = '<a href="/about/ada/">Ada Park</a>'
        for body in (f"<article><aside><nav>{link}</nav></aside><p>{WORDS}</p></article>",
                     f"<aside>{link}</aside><article><p>{WORDS}</p></article>",
                     f'<article><aside class="related">{link}</aside><p>{WORDS}</p></article>'):
            with self.subTest(body=body[:30]):
                html = page(body=body, jsonld=[article()])
                issues = pages.authorship(self.ctx({**ADA, "guides/a/index.html": html}))
                self.assertIn("no byline link", issues[0].message)

    def test_absolute_author_link_counts(self):
        html = page(body='<article><p>By <a href="https://example.com/about/ada/#top">Ada Park</a></p></article>',
                    jsonld=[article()])
        self.assertEqual(pages.authorship(self.ctx({**ADA, "guides/a/index.html": html})), [])

    def test_author_page_must_exist_be_indexable_and_say_something(self):
        for ada, expected in (({}, "does not exist"), ({"about/ada/index.html": author_page(robots="noindex")}, "noindex"),
                              ({"about/ada/index.html": author_page(body="No items found.")}, "words of its own")):
            with self.subTest(expected=expected):
                issues = pages.authorship(self.ctx({**ada, "guides/a/index.html": guide(WORDS)}))
                self.assertIn(expected, issues[0].message)
                self.assertFalse(issues[0].advisory)

    def test_author_page_words_do_not_include_the_menu(self):
        ada = page(h1="Ada", body=f"<nav>{WORDS}</nav><p>hi</p>", jsonld=[{"@type": "Person"}])
        issues = pages.authorship(self.ctx({"about/ada/index.html": ada, "guides/a/index.html": guide(WORDS)}))
        self.assertIn("2 words", issues[0].message)

    def test_author_page_at_the_minimum_passes(self):
        ada = author_page(body=" ".join(["w"] * 28))  # + 2 words in the h1 = 30
        self.assertEqual(pages.authorship(self.ctx({"about/ada/index.html": ada, "guides/a/index.html": guide(WORDS)})), [])

    def test_author_page_without_person_only_warns_and_profilepage_counts(self):
        bare = {"about/ada/index.html": author_page(jsonld=()), "guides/a/index.html": guide(WORDS)}
        issues = pages.authorship(self.ctx(bare))
        self.assertTrue(issues[0].advisory)
        self.assertIn("no Person", issues[0].message)
        profile = [{"@type": "ProfilePage", "mainEntity": {"@type": "Person", "name": "Ada Park"}}]
        files = {"about/ada/index.html": author_page(jsonld=profile), "guides/a/index.html": guide(WORDS)}
        self.assertEqual(pages.authorship(self.ctx(files)), [])

    def test_broken_article_is_reported_not_skipped(self):
        html = page(body=f"<article>{WORDS}</article>",
                    head='<script type="application/ld+json">{"@type": "Article",}</script>')
        ctx = self.ctx({"guides/a/index.html": html, "sitemap.xml": SITEMAP.format("2026-02-01")})
        for check in (pages.authorship, pages.honest_dates):
            self.assertIn("does not parse", check(ctx)[0].message)

    def test_broken_block_of_another_type_is_left_to_r16(self):
        html = page(body=WORDS, head='<script type="application/ld+json">{"@type": "FAQPage",}</script>')
        self.assertEqual(pages.authorship(self.ctx({"index.html": html})), [])


class SeveralAuthors(SiteCase, unittest.TestCase):
    CFG = {"author": {"pages": "/author/"}}

    def post(self, *names, link="/author/bo", byline=None):
        art = article(author=False)
        art["author"] = [{"@type": "Person", "name": n} for n in names]
        text = byline or " and ".join(names)
        return page(body=f'<article><p>By <a href="{link}">{text}</a></p></article>', jsonld=[art])

    def check(self, html):
        files = {"blog/a/index.html": html, "author/bo/index.html": author_page(), "author/index.html": page()}
        return [i.message for i in pages.authorship(self.ctx(files, self.CFG))]

    def test_each_article_is_held_to_its_own_authors(self):
        self.assertEqual(self.check(self.post("Bo Lind")), [])
        self.assertEqual(self.check(self.post("Bo Lind", "Cy Ray")), [])

    def test_one_of_two_authors_not_visible(self):
        self.assertIn("not visible", self.check(self.post("Bo Lind", "Cy Ray", byline="Bo Lind"))[0])

    def test_escaped_name_matches_the_visible_one(self):
        self.assertEqual(self.check(self.post("Bo &amp; Co")), [])

    def test_link_to_the_section_index_is_not_a_byline(self):
        self.assertIn("no byline link to /author/", self.check(self.post("Bo Lind", link="/author/"))[0])


class Dates(SiteCase, unittest.TestCase):
    def files(self, published="2026-01-01", modified="2026-02-01", lastmod="2026-02-01"):
        return {"guides/a/index.html": guide(WORDS, jsonld=article(published, modified)),
                "sitemap.xml": SITEMAP.format(lastmod)}

    def test_consistent_dates_pass(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files())), [])

    def test_same_day_published_and_modified_passes(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files("2026-02-01", "2026-02-01"))), [])

    def test_lastmod_with_time_matches_the_day(self):
        self.assertEqual(pages.honest_dates(self.ctx(self.files(lastmod="2026-02-01T10:00:00+00:00"))), [])

    def test_lastmod_behind(self):
        self.assertIn("!= dateModified", pages.honest_dates(self.ctx(self.files(lastmod="2026-01-15")))[0].message)

    def test_modified_before_published(self):
        issues = pages.honest_dates(self.ctx(self.files("2026-03-01", "2026-02-01")))
        self.assertIn("before datePublished", issues[0].message)

    def test_future_date(self):
        issues = pages.honest_dates(self.ctx(self.files(modified="2027-01-01", lastmod="2027-01-01")))
        self.assertIn("future", issues[0].message)

    def test_missing_dates_and_missing_lastmod(self):
        files = {"guides/a/index.html": guide(WORDS, jsonld={"@type": "Article", "author": {"name": "A"}}),
                 "guides/b/index.html": guide(WORDS), "sitemap.xml": SITEMAP.format("2026-02-01")}
        messages = " ".join(i.message for i in pages.honest_dates(self.ctx(files)))
        self.assertIn("missing datePublished", messages)
        self.assertIn("/guides/b/ (no lastmod", messages)

    def test_excluded_section_is_not_judged(self):
        files = {**self.files(lastmod="2026-01-15"), "news/x/index.html": guide(WORDS)}
        cfg = {"rules": {"R12": {"level": "block", "exclude": ["/news/", "/guides/"]}}}
        self.assertEqual(pages.honest_dates(self.ctx(files, cfg)), [])

    def test_no_sitemap(self):
        self.assertIn("sitemap.xml", pages.honest_dates(self.ctx({"index.html": page()}))[0].message)


class JsonLd(SiteCase, unittest.TestCase):
    def test_broken_block_and_valid_block(self):
        bad = page(head='<script type="application/ld+json">{"a": 1,}</script>')
        issues = pages.valid_jsonld(self.ctx({"a/index.html": bad, "b/index.html": page(jsonld=[{"@type": "Thing"}])}))
        self.assertEqual(len(issues), 1)
        self.assertTrue(issues[0].message.startswith("/a/ ("))


class NoTrailingSlash(SiteCase, unittest.TestCase):
    """A CMS that publishes /guides/a instead of /guides/a/ gets the same verdicts."""

    def test_dates_and_inbound_links(self):
        sm = "<url><loc>https://example.com/guides/a</loc><lastmod>2026-02-01</lastmod></url>"
        self.assertEqual(pages.honest_dates(self.ctx({"guides/a/index.html": guide(WORDS), "sitemap.xml": sm})), [])
        files = {f"guides/{s}/index.html": guide(WORDS, links=["/guides/c", "https://example.com/guides/c?x=1"]) for s in "ab"}
        files["guides/c/index.html"] = guide(WORDS)
        self.assertFalse(any("/guides/c/" in i.message for i in pages.inbound_links(self.ctx(files))))


class InboundLinks(SiteCase, unittest.TestCase):
    def test_counts_distinct_prose_sources_only(self):
        files = {
            "guides/a/index.html": guide(WORDS, links=["/guides/c/", "/guides/c/"]),
            "guides/b/index.html": guide(WORDS, links=["https://example.com/guides/c/#x"]),
            "guides/c/index.html": guide(WORDS, links=["/guides/c/"]),
            "index.html": page(body='<main><a href="/guides/a/">home links do not count</a></main>'),
        }
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertFalse(any("/guides/c/" in m for m in msgs))
        self.assertTrue(any(m.startswith("/guides/a/ gets 0") for m in msgs))

    def test_self_links_do_not_count(self):
        files = {"guides/a/index.html": guide(WORDS, links=["/guides/a/", "/guides/b/"]),
                 "guides/b/index.html": guide(WORDS, links=["/guides/a/"])}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertIn("/guides/a/ gets 1 prose link(s), minimum 2", msgs)

    def test_related_block_does_not_count(self):
        related = '<article><p>x</p><section class="related"><a href="/guides/b/">b</a></section></article>'
        files = {"guides/a/index.html": page(body=related, jsonld=[article()]), "guides/b/index.html": guide(WORDS)}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files))]
        self.assertTrue(any(m.startswith("/guides/b/ gets 0") for m in msgs))

    def test_excluded_sources(self):
        files = {"guides/news/index.html": guide(WORDS, links=["/guides/b/"]),
                 "guides/x/index.html": guide(WORDS, links=["/guides/b/"]), "guides/b/index.html": guide(WORDS)}
        cfg = {"rules": {"R13": {"level": "warn", "min_inbound": 2, "exclude_sources": ["/guides/news/"]}}}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files, cfg))]
        self.assertTrue(any(m.startswith("/guides/b/ gets 1") for m in msgs))

    def test_new_paths_limit_the_targets(self):
        files = {"guides/a/index.html": guide(WORDS), "guides/b/index.html": guide(WORDS)}
        msgs = [i.message for i in pages.inbound_links(self.ctx(files, new=["/guides/b/"]))]
        self.assertEqual(len(msgs), 1)
        self.assertIn("/guides/b/", msgs[0])


class AnchorConflicts(SiteCase, unittest.TestCase):
    @staticmethod
    def linking(*pairs):
        return guide(WORDS + " ".join(f'<a href="{h}">{t}</a>' for h, t in pairs))

    def test_one_text_to_two_pages_warns_with_counts(self):
        files = {"guides/a/index.html": self.linking(("/guides/c/", "Memory for Claude")),
                 "guides/b/index.html": self.linking(("/guides/c/", "memory for claude"), ("/guides/d/", "Memory  for Claude")),
                 "guides/c/index.html": guide(WORDS), "guides/d/index.html": guide(WORDS)}
        msgs = [i.message for i in pages.anchor_conflicts(self.ctx(files))]
        self.assertEqual(msgs, ["'Memory for Claude' leads to 2 pages: /guides/c/ (2), /guides/d/ (1)"])

    def test_same_text_same_page_generic_and_missing_pages_pass(self):
        files = {"guides/a/index.html": self.linking(("/guides/c/", "export notes"), ("/guides/d/", "here"),
                                                     ("/guides/gone/", "export notes"), ("https://other.org/", "export notes")),
                 "guides/b/index.html": self.linking(("/guides/c/#step", "Export notes"), ("/guides/c/", "here")),
                 "guides/c/index.html": guide(WORDS), "guides/d/index.html": guide(WORDS)}
        self.assertEqual(pages.anchor_conflicts(self.ctx(files)), [])

    def test_translations_of_one_page_count_as_one(self):
        def alt(h1):
            return page(h1=h1, body=WORDS, head='<link rel="alternate" hreflang="es" href="/guias/c/">'
                                                 '<link rel="alternate" hreflang="en" href="/guides/c/">')
        files = {"guides/a/index.html": self.linking(("/guides/c/", "Memory Brain"), ("/guias/c/", "Memory Brain")),
                 "guides/c/index.html": alt("C"), "guias/c/index.html": alt("C es")}
        self.assertEqual(pages.anchor_conflicts(self.ctx(files)), [])
        files["guides/d/index.html"] = guide(WORDS)
        files["guides/b/index.html"] = self.linking(("/guides/d/", "Memory Brain"))
        msgs = [i.message for i in pages.anchor_conflicts(self.ctx(files))]
        self.assertEqual(msgs, ["'Memory Brain' leads to 3 pages: /guias/c/ (1), /guides/c/ (1), /guides/d/ (1)"])

    def test_menus_do_not_count(self):
        nav = '<nav><a href="/guides/d/">export notes</a></nav>'
        files = {"guides/a/index.html": self.linking(("/guides/c/", "export notes")).replace("<article>", nav + "<article>"),
                 "guides/c/index.html": guide(WORDS), "guides/d/index.html": guide(WORDS)}
        self.assertEqual(pages.anchor_conflicts(self.ctx(files)), [])


class AnswerFirst(SiteCase, unittest.TestCase):
    CFG = {"rules": {"R14": {"level": "warn", "answer_class": "answer", "max_first_sentence_words": 35,
                             "filler_openers": ["welcome", "in this guide"]}}}

    def check(self, html, url="guides/a/index.html", cfg=None):
        return pages.answer_first(self.ctx({url: html}, self.CFG if cfg is None else cfg))

    def test_short_answer_passes(self):
        self.assertEqual(self.check(guide(WORDS)), [])

    def test_only_the_first_sentence_is_measured(self):
        answer = "Short first sentence. " + " ".join(["More"] * 80) + "."
        self.assertEqual(self.check(guide(WORDS, answer=answer)), [])

    def test_long_first_sentence(self):
        answer = " ".join(["word"] * 36) + "."
        self.assertIn("36 words", self.check(guide(WORDS, answer=answer))[0].message)

    def test_exactly_the_limit_passes(self):
        self.assertEqual(self.check(guide(WORDS, answer=" ".join(["word"] * 35) + ".")), [])

    def test_filler_opener(self):
        self.assertIn("filler", self.check(guide(WORDS, answer="In this guide we explain it."))[0].message)

    def test_missing_answer_class(self):
        html = guide(WORDS).replace('class="answer"', 'class="intro"')
        self.assertIn("lacks class", self.check(html)[0].message)

    def test_answer_class_optional(self):
        html = guide(WORDS).replace('class="answer"', "")
        self.assertEqual(self.check(html, cfg={}), [])

    def test_no_paragraph_after_h1(self):
        self.assertIn("no paragraph", self.check(page(body="<ul><li>x</li></ul>"))[0].message)

    def test_non_guides_are_skipped(self):
        self.assertEqual(self.check(page(body="<p>Welcome to the page.</p>"), url="about/index.html"), [])

    def test_first_sentence_split(self):
        self.assertEqual(pages.first_sentence("It works. Then more. And more."), "It works.")
        self.assertEqual(pages.first_sentence("Version 2.1 is out. Next."), "Version 2.1 is out.")


class Entity(SiteCase, unittest.TestCase):
    def home(self, sameas):
        return {"index.html": page(jsonld=[{"@type": ["Organization", "Thing"], "sameAs": sameas}])}

    def test_target_reached(self):
        urls = [f"https://p{i}.test" for i in range(4)]
        self.assertEqual(pages.entity(self.ctx(self.home(urls))), [])

    def test_below_target_is_advisory(self):
        issues = pages.entity(self.ctx(self.home(["https://a.test", "https://b.test"])))
        self.assertTrue(issues[0].advisory)

    def test_below_minimum_blocks_and_http_does_not_count(self):
        issues = pages.entity(self.ctx(self.home(["https://a.test", "http://b.test"])))
        self.assertFalse(issues[0].advisory)
        self.assertIn("1 https", issues[0].message)

    def test_single_string_sameas(self):
        self.assertEqual(pages.home_sameas(self.ctx(self.home("https://a.test")).site.pages), ["https://a.test"])

    def test_no_organization(self):
        self.assertIn("no Organization", pages.entity(self.ctx({"index.html": page()}))[0].message)


if __name__ == "__main__":
    unittest.main()


class IgnoredPaths(SiteCase, unittest.TestCase):
    """A folder that is on disk but is never published (a local preview, a build cache) is not part of the site."""

    FILES = {"index.html": page(body=f"<p>{WORDS}</p>"), "_review/index.html": "<html><head><title>draft</title></head></html>",
             "_reviews/index.html": page(body=f"<p>{WORDS}</p>")}

    def test_a_page_under_an_ignored_path_is_not_a_page(self):
        ctx = self.ctx(self.FILES, {"ignore_paths": ["/_review/"]})
        self.assertEqual(sorted(ctx.site.pages), ["/", "/_reviews/"])
        self.assertEqual(pages.text_content(ctx), [])

    def test_without_the_setting_it_is_checked_like_any_other(self):
        self.assertIn("/_review/", self.ctx(self.FILES).site.pages)

    def test_an_entry_that_is_not_a_path_from_the_root_is_an_error(self):
        with self.assertRaises(ValueError):
            self.ctx(self.FILES, {"ignore_paths": ["_review"]})
