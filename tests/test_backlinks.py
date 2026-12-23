import unittest

from geo_harness import backlinks
from tests.helpers import SiteCase


class Reader(SiteCase, unittest.TestCase):
    def read(self, text, encoding="utf-8"):
        path = self.site_dir({"x.csv": ""}) / "x.csv"
        path.write_bytes(text.encode(encoding))
        return backlinks.linking_domains(path)

    def test_the_names_the_guides_give(self):
        cases = {"source_url,anchor_text,target_url\nhttps://www.a.example/x,t,https://rival.example/": "utf-8-sig",
                 "Target Url;Source Url\nhttps://rival.example/;https://a.example/x": "utf-8",
                 "Domain\tLinks\na.example\t4": "utf-16"}
        for text, encoding in cases.items():
            with self.subTest(text=text):
                self.assertEqual(set(self.read(text, encoding)), {"a.example"})

    def test_unknown_columns_and_empty_exports_are_errors(self):
        with self.assertRaisesRegex(ValueError, "got .'target url'"):
            self.read("target_url\nhttps://rival.example/")
        with self.assertRaisesRegex(ValueError, "no linking domains"):
            self.read("domain\n\nTotal\n")


class Gap(unittest.TestCase):
    def test_order_and_what_is_left_out(self):
        rivals = {"p": {"cited.example": "cited.example", "both.example": "both.example", "mine.example": "x"},
                  "q": {"both.example": "both.example", "one.example": "one.example", "blog.acme.example": "x"}}
        rows = backlinks.gap(rivals, ["mine.example"], ["acme.example"], [{"sources": "https://cited.example/a"}])
        self.assertEqual([(r["domain"], len(r["rivals"]), r["cited_in"]) for r in rows],
                         [("cited.example", 1, 1), ("both.example", 2, 0), ("one.example", 1, 0)])


if __name__ == "__main__":
    unittest.main()
