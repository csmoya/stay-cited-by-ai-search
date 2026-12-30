import unittest

from geo_harness.checks import markup
from geo_harness.extract import extract
from tests.helpers import WORDS, SiteCase

HEAD = '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>T</title></head>'


def doc(body, head=HEAD):
    return f"{head}<body><h1>Heading</h1><p>{WORDS}</p>{body}</body></html>"


class HtmlBasics(SiteCase, unittest.TestCase):
    def test_well_formed_page_passes(self):
        self.assertEqual(markup.html_basics(self.ctx({"index.html": doc("")})), [])

    def test_each_missing_piece_is_named(self):
        bare = "<html><head><title>T</title><title>U</title><meta name=viewport content='width=980'></head>"
        msg = markup.html_basics(self.ctx({"index.html": doc("<p>Lorem ipsum dolor</p>", head=bare)}))[0].message
        for part in ("no <!DOCTYPE html>", "no charset", "no lang", "lacks width=device-width", "2 <title>", "lorem ipsum"):
            self.assertIn(part, msg)

    def test_charset_in_http_equiv_counts(self):
        head = HEAD.replace('<meta charset="utf-8">', '<meta http-equiv="Content-Type" content="text/html; charset=utf-8">')
        self.assertEqual(markup.html_basics(self.ctx({"index.html": doc("", head=head)})), [])

    def test_noindex_pages_are_not_judged(self):
        head = HEAD.replace("<title>", '<meta name="robots" content="noindex"><title>').replace(' lang="en"', "")
        self.assertEqual(markup.html_basics(self.ctx({"index.html": doc("", head=head)})), [])


class Extract(unittest.TestCase):
    def test_names_come_from_text_alt_aria_title_and_svg_title(self):
        d = extract('<a href="/a">Text</a><a href="/b"><img src=x alt="Logo"></a><a href="/c" aria-label="C"></a>'
                    '<a href="/d" title="D"></a><a href="/e"><svg><title>GitHub</title></svg></a>'
                    '<a href="/f"><svg aria-label="F"></svg></a><button>OK</button>')
        self.assertEqual(d.unnamed, [])

    def test_unnamed_and_hidden(self):
        d = extract('<a href="/x"><img src=x alt=""></a><button></button><a href="/h" hidden></a>'
                    '<a href="/i" aria-hidden="true"></a><div style="display:none"><a href="/j"></a></div><a name="top"></a>')
        self.assertEqual(d.unnamed, ["a /x", "button button"])

    def test_labels(self):
        d = extract('<label for="e">Email</label><input id="e"><label>Name <input name="n"></label>'
                    '<input name="q" aria-label="Search"><input type="submit"><input type="hidden" name="h">'
                    '<input name="bare"><select name="s"></select><textarea name="t" title="Message"></textarea>')
        self.assertEqual(d.unlabeled, ["input bare", "select s"])

    def test_document_facts(self):
        d = extract(doc('<h3 hidden>x</h3><h2>y</h2><h4>z</h4>'))
        self.assertEqual((d.doctype, d.lang, d.charset, d.heading_levels), ("DOCTYPE html", "en", True, [1, 2, 4]))


class Accessibility(SiteCase, unittest.TestCase):
    def test_clean_page_passes(self):
        self.assertEqual(markup.accessibility(self.ctx({"index.html": doc('<h2>A</h2><a href="/x">x</a>')})), [])

    def test_findings(self):
        body = '<h2>A</h2><h4>B</h4><h2>C</h2><h5>D</h5><a href="/icon"></a><button></button><input name="q">'
        msg = markup.accessibility(self.ctx({"index.html": doc(body)}))[0].message
        for part in ("1 link(s) without a name (first: /icon)", "1 button(s) without a name",
                     "1 form field(s) without a label (first: input q)", "heading jumps h2 to h4 and 1 more"):
            self.assertIn(part, msg)

    def test_going_back_up_is_not_a_jump(self):
        self.assertEqual(markup.accessibility(self.ctx({"index.html": doc("<h2>A</h2><h3>B</h3><h2>C</h2>")})), [])


if __name__ == "__main__":
    unittest.main()
