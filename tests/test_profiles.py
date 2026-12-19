import unittest

from geo_harness.config import Config
from geo_harness.live import profiles

CFG = Config({
    "site": {"url": "https://www.example.com", "brand": "Acme Notes", "confused_with": ["acmenotes.app"]},
    "live": {"profiles": [
        {"id": "code", "url": "https://code.test/acme", "type": "sameAs"},
        {"id": "pkg", "url": "https://pkg.test/api/acme.json", "type": "sameAs", "sameas": "https://pkg.test/acme"},
        {"id": "dir", "url": "https://dir.test/acme", "type": "directory"},
    ]},
})
GOOD = 'Acme Notes keeps notes as files. <a href="https://example.com/">example.com</a>'


def reader(pages):
    return lambda url: pages.get(url, (404, ""))


class LinkRels(unittest.TestCase):
    def test_rel_per_link(self):
        html = ('<a href="https://example.com/">a</a><a rel="nofollow" href="https://www.example.com/x">b</a>'
                '<a href="https://example.community/">no</a><a>no href</a>')
        self.assertEqual(profiles.link_rels(html, "example.com"), ["", "nofollow"])

    def test_follow_summary(self):
        r = profiles.ProfileReport("x", "u", "sameAs", 200, rels=["nofollow ugc"])
        self.assertEqual(r.follow, "nofollow")
        r.rels.append("")
        self.assertEqual(r.follow, "follow")
        self.assertEqual(profiles.ProfileReport("x", "u", "sameAs", 200).follow, "no link to the site")
        self.assertEqual(profiles.ProfileReport("x", "u", "sameAs", 200, url_as_text=True).follow,
                         "URL in the data, no <a>")

    def test_url_written_out_without_a_link(self):
        self.assertTrue(profiles.url_in_text('{"home_page": "https://example.com/"}', "example.com"))
        self.assertTrue(profiles.url_in_text('"url":"https:\\/\\/www.example.com"', "example.com"))
        self.assertFalse(profiles.url_in_text("https://example.com.evil.io/", "example.com"))
        self.assertFalse(profiles.url_in_text("see example.com", "example.com"))


class Analyze(unittest.TestCase):
    def test_good_profile(self):
        problems, notes, rels = profiles.analyze(GOOD, "Acme Notes", "example.com")
        self.assertEqual((problems, notes, rels), ([], [], [""]))

    def test_missing_brand_and_domain(self):
        problems, _, _ = profiles.analyze("something else", "Acme Notes", "example.com")
        self.assertEqual(len(problems), 2)

    def test_lookalike_is_a_note_not_a_problem(self):
        problems, notes, _ = profiles.analyze(GOOD + " not acmenotes.app", "Acme Notes", "example.com", ["acmenotes.app"])
        self.assertEqual(problems, [])
        self.assertIn("acmenotes.app", notes[0])


class Check(unittest.TestCase):
    def test_statuses(self):
        pages = {"https://code.test/acme": (200, GOOD), "https://pkg.test/api/acme.json": (403, ""),
                 "https://dir.test/acme": (0, "")}
        reports, _ = profiles.check(CFG, reader(pages))
        by_id = {r.id: r for r in reports}
        self.assertEqual(by_id["code"].problems, [])
        self.assertFalse(by_id["pkg"].checkable)
        self.assertEqual(by_id["pkg"].problems, [])
        self.assertEqual(by_id["dir"].problems, ["does not answer"])

    def test_url_in_api_data_counts_and_a_bare_mention_does_not(self):
        api = '{"info": {"name": "Acme Notes", "home_page": "https://example.com/"}}'
        r = profiles.check(CFG, reader({"https://code.test/acme": (200, api)}))[0][0]
        self.assertEqual((r.problems, r.links_back, r.follow), ([], True, "URL in the data, no <a>"))
        r = profiles.check(CFG, reader({"https://code.test/acme": (200, "Acme Notes lives at example.com")}))[0][0]
        self.assertEqual((r.problems, r.links_back), ([], False))

    def test_www_is_stripped_from_the_domain(self):
        reports, _ = profiles.check(CFG, reader({"https://code.test/acme": (200, GOOD)}))
        self.assertEqual(reports[0].rels, [""])

    def test_sameas_cross_check(self):
        _, cross = profiles.check(CFG, reader({}), home_sameas=["https://code.test/acme", "https://old.test/acme"])
        self.assertEqual(len(cross), 2)
        self.assertIn("https://pkg.test/acme", cross[0])
        self.assertIn("https://old.test/acme", cross[1])

    def test_cross_check_passes_when_lists_match(self):
        _, cross = profiles.check(CFG, reader({}), home_sameas=["https://code.test/acme", "https://pkg.test/acme"])
        self.assertEqual(cross, [])


if __name__ == "__main__":
    unittest.main()
