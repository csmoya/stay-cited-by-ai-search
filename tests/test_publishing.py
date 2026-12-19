import unittest

from geo_harness.checks import publishing
from tests.helpers import SiteCase, page


def sitemap(*paths):
    return "<urlset>" + "".join(f"<url><loc>https://example.com{p}</loc></url>" for p in paths) + "</urlset>"


class SitemapGates(SiteCase, unittest.TestCase):
    def test_matching_sitemap_passes_and_noindex_pages_stay_out(self):
        files = {"index.html": page(), "a/index.html": page(), "draft/index.html": page(robots="noindex"),
                 "sitemap.xml": sitemap("/", "/a/")}
        ctx = self.ctx(files)
        self.assertEqual(publishing.sitemap_matches_disk(ctx), [])
        self.assertEqual(publishing.no_noindex_in_sitemap(ctx), [])

    def test_missing_and_extra_entries(self):
        files = {"index.html": page(), "a/index.html": page(), "draft/index.html": page(robots="noindex"),
                 "sitemap.xml": sitemap("/", "/gone/", "/draft/")}
        messages = [i.message for i in publishing.sitemap_matches_disk(self.ctx(files))]
        self.assertIn("missing from sitemap: /a/", messages)
        self.assertIn("in sitemap but not on disk: /gone/", messages)
        self.assertIn("in sitemap but noindex: /draft/", messages)

    def test_noindex_in_sitemap(self):
        files = {"index.html": page(), "draft/index.html": page(robots="noindex"), "sitemap.xml": sitemap("/", "/draft/")}
        self.assertEqual(len(publishing.no_noindex_in_sitemap(self.ctx(files))), 1)

    def test_urls_without_trailing_slash_match(self):
        files = {"index.html": page(), "a/index.html": page(), "sitemap.xml":
                 "<loc>https://example.com</loc><loc>https://example.com/a</loc>"}
        self.assertEqual(publishing.sitemap_matches_disk(self.ctx(files)), [])

    def test_pretty_url_served_from_a_html_file(self):
        files = {"index.html": page(), "map.html": page(), "hidden.html": page(robots="noindex"),
                 "sitemap.xml": sitemap("/", "/map", "/hidden", "/nowhere")}
        messages = [i.message for i in publishing.sitemap_matches_disk(self.ctx(files))]
        self.assertNotIn("in sitemap but not on disk: /map/", messages)
        self.assertIn("in sitemap but noindex: /hidden/ (hidden.html)", messages)
        self.assertIn("in sitemap but not on disk: /nowhere/", messages)

    def test_url_of_another_host_in_the_sitemap(self):
        files = {"index.html": page(), "sitemap.xml": "<loc>https://example.com/</loc><loc>https://old.test/</loc>"}
        self.assertIn("not on disk: https://old.test/", publishing.sitemap_matches_disk(self.ctx(files))[0].message)

    def test_page_with_its_canonical_elsewhere_may_stay_out(self):
        dup = page(head='<link rel="canonical" href="https://example.com/a/">')
        files = {"a/index.html": page(), "dup/index.html": dup, "sitemap.xml": sitemap("/a/")}
        self.assertEqual(publishing.sitemap_matches_disk(self.ctx(files)), [])

    def test_missing_sitemap(self):
        self.assertIn("missing", publishing.sitemap_matches_disk(self.ctx({"index.html": page()}))[0].message)


class NoPageDisappears(SiteCase, unittest.TestCase):
    def cfg(self, inventory):
        return {"rules": {"G3": {"level": "block", "inventory": inventory}}}

    def test_inventory_file_relative_to_config(self):
        files = {"index.html": page(), "a/index.html": page(), "live.txt": "/\n/a\n/b/\n# comment\n"}
        issues = publishing.no_page_disappears(self.ctx(files, self.cfg("live.txt")))
        self.assertEqual([i.message for i in issues], ["would 404: /b/"])

    def test_inventory_loses_indexable_page(self):
        files = {"index.html": page(), "a/index.html": page(robots="noindex"), "live.txt": "/\n/a/\n"}
        issues = publishing.no_page_disappears(self.ctx(files, self.cfg("live.txt")))
        self.assertIn("noindex", issues[0].message)
        self.assertEqual(issues[0].url, "/a/")

    def test_inventory_from_url_uses_fetcher(self):
        seen = []

        def fetch(url):
            seen.append(url)
            return "/\n/old/\n"
        ctx = self.ctx({"index.html": page()}, self.cfg("https://example.com/published.txt"), fetch=fetch)
        self.assertEqual([i.message for i in publishing.no_page_disappears(ctx)], ["would 404: /old/"])
        self.assertEqual(seen, ["https://example.com/published.txt"])

    def test_no_inventory_configured_is_an_issue(self):
        self.assertIn("no inventory", publishing.no_page_disappears(self.ctx({"index.html": page()}))[0].message)

    def test_empty_inventory_requires_live_evidence(self):
        cfg = self.cfg("live.txt")
        files = {"index.html": page(), "live.txt": ""}
        ctx = self.ctx(files, cfg, fetch=lambda url: sitemap("/", "/old/"))
        self.assertEqual([i.message for i in publishing.no_page_disappears(ctx)], ["would 404: /old/"])
        self.assertTrue(publishing.no_page_disappears(self.ctx(files, cfg, fetch=lambda url: "<html/>")))
        guide = dict(files, **{"guide/index.html": page()})
        live = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/guide/index.html</loc></url><url><loc>https://example.com/guide</loc></url><url><loc>https://other.example/x/</loc></url></urlset>'
        self.assertEqual(publishing.no_page_disappears(self.ctx(guide, cfg, fetch=lambda url: live)), [])
        cfg["rules"]["G3"]["first_publish"] = True
        self.assertEqual(publishing.no_page_disappears(self.ctx(files, cfg)), [])

    def test_missing_inventory_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            publishing.no_page_disappears(self.ctx({"index.html": page()}, self.cfg("nope.txt")))

    def test_inventory_lines_are_indexable_pages(self):
        files = {"index.html": page(), "b/index.html": page(), "d/index.html": page(robots="noindex")}
        self.assertEqual(publishing.inventory_lines(self.ctx(files)), ["/", "/b/"])


if __name__ == "__main__":
    unittest.main()
