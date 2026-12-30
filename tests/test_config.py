import json
import unittest

from geo_harness.config import Config, ConfigError, deep_merge, find_config, load
from tests.helpers import SiteCase


class ConfigTests(SiteCase, unittest.TestCase):
    def test_deep_merge_keeps_defaults(self):
        out = deep_merge({"a": {"x": 1, "y": 2}, "b": 1}, {"a": {"y": 3}})
        self.assertEqual(out, {"a": {"x": 1, "y": 3}, "b": 1})

    def test_rule_override_keeps_default_params(self):
        c = Config({"rules": {"R10": {"level": "warn"}}})
        self.assertEqual(c.rule("R10"), {"level": "warn", "min_words": 100})

    def test_bad_level(self):
        with self.assertRaises(ConfigError):
            Config({"rules": {"R1": {"level": "maybe"}}})

    def test_exclude_must_be_a_list_of_paths(self):
        for bad in ("/news/", ["news/"], [1]):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                Config({"rules": {"R25": {"level": "warn", "exclude": bad}}})
        Config({"rules": {"R25": {"level": "warn", "exclude": ["/news/"]}}})

    def test_bad_url(self):
        with self.assertRaises(ConfigError):
            Config({"site": {"url": "example.com"}})

    def test_unknown_rule_is_off(self):
        self.assertEqual(Config().level("Z9"), "off")

    def test_guides_and_languages(self):
        c = Config({"guides": [{"prefix": "/guides/", "lang": "en"}, {"prefix": "/guias/", "lang": "es"}]})
        self.assertTrue(c.is_guide("/guias/x/"))
        self.assertFalse(c.is_guide("/guias/"))
        self.assertEqual(c.lang_of("/guias/x/"), "es")
        self.assertIsNone(c.lang_of("/blog/x/"))

    def test_paths_in_the_file_work_with_and_without_trailing_slash(self):
        c = Config({"target_queries": {"/g/a": "q"}, "reviewed_pairs": [{"pair": ["/g/a", "/g/b"], "why": "x"}],
                    "coverage": {"t": {"pages": ["/g/a"], "subquestions": {}}}, "author": {"page": "/about/ada"}})
        self.assertEqual(c["target_queries"], {"/g/a/": "q"})
        self.assertEqual(c["reviewed_pairs"][0]["pair"], ["/g/a/", "/g/b/"])
        self.assertEqual(c["coverage"]["t"]["pages"], ["/g/a/"])
        self.assertEqual(c["author"]["page"], "/about/ada/")

    def test_a_reviewed_pair_written_as_a_bare_list_is_an_error(self):
        for bad in (["/g/a/", "/g/b/"], {"pair": ["/g/a/"]}, {"why": "x"}):
            with self.assertRaisesRegex(ConfigError, "reviewed_pairs entries"):
                Config({"reviewed_pairs": [bad]})

    def test_find_and_load_relative_paths(self):
        root = self.site_dir({"geo.json": json.dumps({"_note": "ignored", "site": {"url": "https://a.test/"}}),
                              "site/index.html": "<h1>x</h1>"})
        path = find_config(root / "site")
        self.assertEqual(path, root / "geo.json")
        c = load(path)
        self.assertEqual(c.site_url, "https://a.test")
        self.assertEqual(c.path("inv.txt"), root.resolve() / "inv.txt")
        self.assertNotIn("_note", c.data)

    def test_invalid_json(self):
        root = self.site_dir({"geo.json": "{"})
        with self.assertRaises(ConfigError):
            load(root / "geo.json")


if __name__ == "__main__":
    unittest.main()
