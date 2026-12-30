"""One pass over a page's HTML that collects everything the checks need.

Built on the standard library's HTMLParser instead of regexes so that nesting is respected:
a link inside a <nav> inside an <article> is navigation, not prose.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import List, Optional, Tuple

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}
HIDDEN = {"script", "style", "svg", "noscript", "template"}
CHROME = {"nav", "header", "footer", "aside"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
ROBOTS_NAMES = {"robots", "googlebot"}
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)


@dataclass
class PageData:
    """What a page says, as plain data."""
    title: str = ""
    titles: int = 0
    descriptions: List[str] = field(default_factory=list)
    canonicals: List[str] = field(default_factory=list)
    hreflang: List[Tuple[str, str]] = field(default_factory=list)
    h1: List[str] = field(default_factory=list)
    h1_hidden: int = 0
    robots: List[str] = field(default_factory=list)
    has_data_nosnippet: bool = False
    images_without_alt: int = 0
    jsonld: List[dict] = field(default_factory=list)
    jsonld_broken: List[Tuple[str, str]] = field(default_factory=list)  # (parser error, raw block)
    text: str = ""
    content_text: str = ""  # visible text without menus, header, footer and asides
    prose_text: str = ""
    prose_anchors: List[Tuple[str, str]] = field(default_factory=list)  # (href, text) of each prose link
    prose_blocks: List[str] = field(default_factory=list)  # each <p> and <li> without its headings, with a line break where a link was
    byline_links: List[str] = field(default_factory=list)  # prose links plus the header and asides of the content
    anchors: List[Tuple[str, str]] = field(default_factory=list)
    first_paragraph: Optional[Tuple[str, str]] = None  # (class attribute, text) of the first <p> after the h1
    doctype: str = ""
    lang: Optional[str] = None  # the <html lang>, None without one
    charset: bool = False
    viewport: Optional[str] = None
    unnamed: List[str] = field(default_factory=list)  # visible links and buttons a screen reader cannot name
    unlabeled: List[str] = field(default_factory=list)  # visible form fields without a label
    heading_levels: List[int] = field(default_factory=list)  # visible h1-h6 in document order

    @property
    def prose_links(self) -> List[str]:
        return [href for href, _ in self.prose_anchors]

    @property
    def robots_directives(self) -> str:
        return ", ".join(self.robots)

    @property
    def indexable(self) -> bool:
        return not re.search(r"\b(noindex|none)\b", self.robots_directives)


@dataclass
class _Frame:
    tag: str
    hidden: bool = False
    chrome: bool = False
    not_byline: bool = False  # menus, footers and ignored blocks: a link there does not sign the page
    template: bool = False  # repeated on every page: chrome, except a <header> inside the content
    invisible: bool = False
    article: bool = False
    main: bool = False


class _Extractor(HTMLParser):
    def __init__(self, ignore_classes, hidden_classes=()):
        super().__init__(convert_charrefs=True)
        self.ignore_classes = set(ignore_classes)
        self.hidden_classes = set(hidden_classes)
        self.d = PageData()
        self.stack: List[_Frame] = []
        self._text, self._title, self._h1 = [], [], None
        self._content = []
        self._article_text, self._main_text = [], []
        self._article_bylines, self._main_bylines = [], []
        self._article_anchors, self._main_anchors = [], []  # (href, [text])
        self._article_blocks, self._main_blocks = [], []    # [text]
        self._link = None  # text of the open prose link
        self._blocks = []  # (tag, [text]) of the open <p> and <li>, innermost last
        self._saw_article = False
        self._jsonld = None
        self._h1_done = False
        self._para = None  # (class, [text]) while capturing the first paragraph
        self._named = []  # open <a href> and <button>: [tag, named, [text], what]
        self._fields = []  # (id, named, what) of each visible form field
        self._label_for = set()

    # --- state derived from the open elements -------------------------------------------
    def _any(self, flag):
        return any(getattr(f, flag) for f in self.stack)

    def _in(self, tag):
        return any(f.tag == tag for f in self.stack)

    # --- parser callbacks ---------------------------------------------------------------
    def handle_decl(self, decl):
        if decl.lower().startswith("doctype"):
            self.d.doctype = decl

    def _visible(self, a) -> bool:
        return not (self._any("hidden") or self._any("invisible") or "hidden" in a
                    or a.get("aria-hidden", "").lower() == "true" or _HIDDEN_STYLE.search(a.get("style", "")))

    def _accessibility(self, tag, a):
        has_name = any(a.get(k, "").strip() for k in ("aria-label", "aria-labelledby", "title"))
        if tag in HEADINGS and self._visible(a):
            self.d.heading_levels.append(int(tag[1]))
        if tag == "label" and a.get("for"):
            self._label_for.add(a["for"])
        elif tag == "img" and a.get("alt", "").strip() and self._named:
            self._named[-1][1] = True  # a linked image names its link
        elif tag == "svg" and has_name and self._named:
            self._named[-1][1] = True
        elif tag in ("a", "button") and (tag == "button" or a.get("href")):
            what = a.get("href") or a.get("class") or tag
            self._named.append([tag, has_name or not self._visible(a), [], what])
        elif tag in ("input", "select", "textarea") and self._visible(a):
            kind = a.get("type", "text").lower() if tag == "input" else tag
            if kind in ("hidden", "submit", "button", "reset", "image"):
                return
            named = has_name or self._in("label")
            self._fields.append((a.get("id", ""), named, f"{tag} {a.get('name') or a.get('id') or kind}".strip()))

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        self._collect_attributes(tag, a)
        self._accessibility(tag, a)
        if tag == "br" and self._blocks:
            self._blocks[-1][1].append(" ")
        if tag in VOID:
            return
        if self._para is not None and tag == "p":
            self._finish_paragraph()
        classes = set(a.get("class", "").split())
        ignored = bool(classes & self.ignore_classes)
        in_content = self._any("article") or self._any("main")
        frame = _Frame(tag, hidden=tag in HIDDEN,
                       chrome=tag in CHROME or ignored,
                       not_byline=ignored or tag in {"nav", "footer"},
                       template=ignored or (tag in CHROME and not (tag == "header" and in_content)),
                       invisible="hidden" in a or bool(_HIDDEN_STYLE.search(a.get("style", "")))
                       or bool(classes & self.hidden_classes),
                       article=tag == "article", main=tag == "main")
        if tag == "article":
            self._saw_article = True
        if tag == "script" and "ld+json" in a.get("type", "").lower():
            self._jsonld = []
        if tag == "h1" and self._h1 is None and not self._any("hidden"):
            self._h1 = []
            if frame.invisible or self._any("invisible"):
                self.d.h1_hidden += 1
        if tag == "title" and not self._any("hidden"):
            self.d.titles += 1
        if tag == "p" and self._h1_done and self.d.first_paragraph is None and self._para is None \
                and not self._any("hidden"):
            self._para = (a.get("class", ""), [])
        self.stack.append(frame)
        if tag in ("p", "li") and not self._any("hidden") and not self._any("chrome"):
            parts = []
            self._blocks.append((tag, parts))
            if self._any("article"):
                self._article_blocks.append(parts)
            if self._any("main"):
                self._main_blocks.append(parts)

    def _collect_attributes(self, tag, a):
        if tag in ("span", "div", "section") and "data-nosnippet" in a:
            self.d.has_data_nosnippet = True
        if tag == "html" and "lang" in a:
            self.d.lang = a["lang"].strip()
        if tag == "meta" and ("charset" in a or "charset=" in a.get("content", "").lower()):
            self.d.charset = True
        if tag == "meta" and a.get("name", "").lower() == "viewport":
            self.d.viewport = a.get("content", "")
        if tag == "meta" and a.get("name", "").lower() in ROBOTS_NAMES:
            self.d.robots.append(a.get("content", "").lower())
        elif tag == "meta" and a.get("name", "").lower() == "description":
            self.d.descriptions.append(_squash(a.get("content", "")))
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel:
                self.d.canonicals.append(a.get("href", "").strip())
            elif "alternate" in rel and "hreflang" in a:
                self.d.hreflang.append((a["hreflang"].strip(), a.get("href", "").strip()))
        elif tag == "img" and "alt" not in a:
            self.d.images_without_alt += 1
        elif tag == "img" and self._h1 is not None:
            self._h1.append(a["alt"])  # a logo with alt text is a valid h1
        elif tag == "img" and self._link is not None:
            self._link.append(a["alt"])  # the alt of a linked image is its anchor text
        elif tag == "a" and a.get("href"):
            href = a["href"]
            self.d.anchors.append((href, a.get("rel", "").lower()))
            if not self._any("hidden") and not self._any("not_byline"):
                if self._any("article"):
                    self._article_bylines.append(href)
                if self._any("main"):
                    self._main_bylines.append(href)
            if not self._any("hidden") and not self._any("chrome"):
                self._link = []
                if self._blocks:
                    self._blocks[-1][1].append("\n")
                if self._any("article"):
                    self._article_anchors.append((href, self._link))
                if self._any("main"):
                    self._main_anchors.append((href, self._link))

    def handle_endtag(self, tag):
        if tag in VOID or not self._in(tag):
            return
        while self.stack:
            frame = self.stack.pop()
            self._close(frame.tag)
            if frame.tag == tag:
                break

    def _close(self, tag):
        if tag == "script" and self._jsonld is not None:
            self._add_jsonld("".join(self._jsonld))
            self._jsonld = None
        elif tag == "title" and not self.d.title:
            self.d.title = _squash("".join(self._title))
        elif tag == "h1" and self._h1 is not None:
            self.d.h1.append(_squash("".join(self._h1)))
            self._h1 = None
            self._h1_done = True
        elif tag == "p" and self._para is not None:
            self._finish_paragraph()
        if tag in ("a", "button") and self._named and self._named[-1][0] == tag:
            t, named, parts, what = self._named.pop()
            if not named and not _squash("".join(parts)):
                self.d.unnamed.append(f"{t} {what}")
        if tag == "a":
            self._link = None
        elif self._blocks and self._blocks[-1][0] == tag:
            self._blocks.pop()

    def _finish_paragraph(self):
        cls, parts = self._para
        self.d.first_paragraph = (cls, _squash("".join(parts)))
        self._para = None

    def handle_data(self, data):
        if self._jsonld is not None:
            self._jsonld.append(data)
            return
        if self._in("title") and not self._any("hidden"):  # an <svg><title> is not the page title
            self._title.append(data)
            return
        if self._named and (not self._any("hidden") or (self._in("svg") and self._in("title"))):
            self._named[-1][2].append(data)  # an icon's <svg><title> names its link
        if self._any("hidden"):
            return
        self._text.append(data)
        if not self._any("template"):
            self._content.append(data)
        if self._h1 is not None:
            self._h1.append(data)
        if self._para is not None:
            self._para[1].append(data)
        if not self._any("chrome"):
            if self._link is not None:
                self._link.append(data)
            elif self._blocks and not any(f.tag in HEADINGS for f in self.stack):
                self._blocks[-1][1].append(re.sub(r"\s+", " ", data))
            if self._any("article"):
                self._article_text.append(data)
            if self._any("main"):
                self._main_text.append(data)

    def _add_jsonld(self, raw):
        try:
            obj = json.loads(raw)
        except ValueError as e:
            self.d.jsonld_broken.append((str(e), raw))
            return
        self.d.jsonld.extend(_flatten_jsonld(obj))

    def result(self) -> PageData:
        if self._para is not None:
            self._finish_paragraph()
        self.d.text = _squash(" ".join(self._text))
        self.d.content_text = _squash(" ".join(self._content))
        prose = self._article_text if self._saw_article else self._main_text
        self.d.prose_text = _squash(" ".join(prose))
        anchors = self._article_anchors if self._saw_article else self._main_anchors
        self.d.prose_anchors = [(href, _squash("".join(text))) for href, text in anchors]
        blocks = self._article_blocks if self._saw_article else self._main_blocks
        self.d.prose_blocks = [b for b in ("".join(parts).strip() for parts in blocks) if b]
        self.d.byline_links = self._article_bylines if self._saw_article else self._main_bylines
        self.d.unlabeled = [what for fid, named, what in self._fields if not named and fid not in self._label_for]
        return self.d


def _flatten_jsonld(obj):
    if isinstance(obj, list):
        return [o for x in obj for o in _flatten_jsonld(x)]
    if isinstance(obj, dict) and isinstance(obj.get("@graph"), list):
        return _flatten_jsonld(obj["@graph"])
    return [obj] if isinstance(obj, dict) else []


def _squash(s):
    return re.sub(r"\s+", " ", s).strip()


def extract(html: str, ignore_classes=(), hidden_classes=()) -> PageData:
    """Parse `html` once. Links and text inside elements with a class in `ignore_classes` are not prose; elements with
    a class in `hidden_classes` are hidden by a stylesheet this parser does not read."""
    p = _Extractor(ignore_classes, hidden_classes)
    p.feed(html)
    p.close()
    return p.result()


def types_of(obj: dict) -> set:
    t = obj.get("@type")
    return set(t) if isinstance(t, list) else {t}


def words(text: str) -> List[str]:
    return re.findall(r"\w+", text)
