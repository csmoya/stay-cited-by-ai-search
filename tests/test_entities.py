import unittest

from geo_harness.checks import entities
from tests.helpers import WORDS, SiteCase, article, guide, page

ORG = "https://example.com/#org"


def org(nid=ORG, name="Acme Notes", logo="https://example.com/logo.png", kind="Organization"):
    return {"@type": kind, "@id": nid, "name": name, "logo": logo, "sameAs": ["https://github.com/acme"]}


def art(**extra):
    obj = article()
    obj.update(extra)
    return obj


class EntityGraph(SiteCase, unittest.TestCase):
    def test_one_entity_defined_once_and_referenced_passes(self):
        files = {"index.html": page(jsonld=[org()]),
                 "guides/a/index.html": guide(WORDS, jsonld=art(publisher={"@id": ORG}))}
        self.assertEqual(entities.entity_graph(self.ctx(files)), [])

    def test_reference_nobody_defines(self):
        files = {"guides/a/index.html": guide(WORDS, jsonld=art(publisher={"@id": ORG, "@type": "Organization"}))}
        issues = entities.entity_graph(self.ctx(files))
        self.assertEqual(len(issues), 1)
        self.assertIn("never defined", issues[0].message)

    def test_a_page_of_the_site_defines_its_own_url(self):
        translated = art(workTranslation={"@id": "https://example.com/guides/b/"})
        files = {"guides/a/index.html": guide(WORDS, jsonld=translated), "guides/b/index.html": guide(WORDS),
                 "guides/c/index.html": guide(WORDS, jsonld=art(isPartOf={"@id": "https://example.com/guides/b/#gone"}))}
        self.assertEqual([i.url for i in entities.entity_graph(self.ctx(files))], ["/guides/c/"])

    def test_outside_ids_are_links_not_debts(self):
        files = {"index.html": page(jsonld=[org() | {"subjectOf": {"@id": "https://www.wikidata.org/wiki/Q1"}}])}
        self.assertEqual(entities.entity_graph(self.ctx(files)), [])

    def test_type_drift_logo_conflict_and_split_identity(self):
        files = {"index.html": page(jsonld=[org()]),
                 "about/index.html": page(jsonld=[org(kind="Corporation", logo="https://example.com/logo-2.png")]),
                 "x/index.html": page(jsonld=[org(nid="https://example.com/about/#org")])}
        text = " | ".join(i.message for i in entities.entity_graph(self.ctx(files)))
        self.assertIn("typed Corporation and Organization", text)
        self.assertIn("2 logos", text)
        self.assertIn("'acme notes' is published under 2 @ids", text)

    def test_graph_and_nested_nodes_are_read(self):
        graph = {"@context": "https://schema.org", "@graph": [org(), {"@type": "WebSite", "@id": "https://example.com/#w",
                                                                     "publisher": {"@id": "https://example.com/#gone"}}]}
        issues = entities.entity_graph(self.ctx({"index.html": page(jsonld=[graph])}))
        self.assertEqual([i.message.split()[0] for i in issues], ["https://example.com/#gone"])


class CitedSources(SiteCase, unittest.TestCase):
    def test_guide_without_outside_links(self):
        files = {"guides/a/index.html": guide(WORDS, links=["/guides/b/"])}
        issues = entities.cited_sources(self.ctx(files))
        self.assertEqual(len(issues), 1)
        self.assertIn("0 outside source(s)", issues[0].message)

    def test_outside_link_counts_but_own_profiles_do_not(self):
        files = {"index.html": page(jsonld=[org()]),
                 "guides/a/index.html": guide(WORDS, links=["https://github.com/acme/x"]),
                 "guides/b/index.html": guide(WORDS, links=["https://developers.google.com/search"])}
        issues = entities.cited_sources(self.ctx(files))
        self.assertEqual([i.url for i in issues], ["/guides/a/"])

    def test_menu_links_and_pages_without_prose_do_not_count(self):
        body = f'<nav><a href="https://w3.org/">W3C</a></nav><p>{WORDS}</p>'
        files = {"index.html": page(body=body), "guides/a/index.html": guide(WORDS).replace("<article>", "<nav>"
                 '<a href="https://w3.org/">W3C</a></nav><article>')}
        self.assertEqual([i.url for i in entities.cited_sources(self.ctx(files))], ["/guides/a/"])

    def test_excluded_sections_are_not_judged(self):
        files = {"news/a/index.html": guide(WORDS), "guides/a/index.html": guide(WORDS)}
        cfg = {"rules": {"R25": {"level": "warn", "min_sources": 1, "exclude": ["/news/"]}},
               "guides": [{"prefix": "/guides/", "lang": "en"}, {"prefix": "/news/", "lang": "en"}]}
        self.assertEqual([i.url for i in entities.cited_sources(self.ctx(files, cfg))], ["/guides/a/"])

    def test_minimum_is_configurable(self):
        files = {"guides/a/index.html": guide(WORDS, links=["https://a.org/", "https://a.org/2"])}
        cfg = {"rules": {"R25": {"level": "warn", "min_sources": 2}}}
        self.assertIn("1 outside source(s), minimum 2", entities.cited_sources(self.ctx(files, cfg))[0].message)


class MarkupMatchesPage(SiteCase, unittest.TestCase):
    def test_visible_headline_passes_regardless_of_case_and_accents(self):
        files = {"guides/a/index.html": guide(WORDS, title="Exportar notas", jsonld=art(headline="exportar NOTAS"))}
        self.assertEqual(entities.markup_matches_page(self.ctx(files)), [])

    def test_headline_not_on_the_page(self):
        files = {"guides/a/index.html": guide(WORDS, jsonld=art(headline="Something else entirely"))}
        self.assertIn("headline", entities.markup_matches_page(self.ctx(files))[0].message)

    def test_product_name_and_faq_questions(self):
        faq = {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Is it free?"},
                                                   {"@type": "Question", "name": "Does it sync?"}]}
        product = {"@type": "Product", "name": "Acme Pro"}
        files = {"p/index.html": page(body="<p>Is it free? Yes.</p>", jsonld=[faq, product])}
        msg = entities.markup_matches_page(self.ctx(files))[0].message
        self.assertIn("product name 'Acme Pro'", msg)
        self.assertIn("1 FAQ question(s)", msg)


if __name__ == "__main__":
    unittest.main()
