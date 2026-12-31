"""R9-R16: per-page checks so that an AI search feature can quote, attribute and date a page.

R9-R12 come from Google's "AI features and your website" and gen-AI attribution guidance; R13-R15 are
site-level habits that make a page and its publisher easy to pick as a source.
"""
from __future__ import annotations

import datetime
import html
import re
from typing import Dict, List, Optional

from ..core import Context, Issue, advisory, summarize
from ..extract import types_of, words
from ..site import Page
from ..urls import site_path
from .titles import normalize

_FIRST_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[A-Z0-9ÁÉÍÓÚÑ¿¡«\"“])")


def article_of(page: Page, article_types) -> Optional[dict]:
    """The first JSON-LD object typed as an article, or None."""
    for obj in page.data.jsonld:
        if types_of(obj) & set(article_types):
            return obj
    return None


def excluded(ctx: Context, rid: str, url: str) -> bool:
    """The page is under a prefix in the rule's `exclude` (a changelog, a news section)."""
    return url.startswith(tuple(ctx.params(rid).get("exclude", ())))


def _per_page(pages: Dict[str, Page], judge) -> List[Issue]:
    bad = []
    for url, page in pages.items():
        reasons = judge(url, page)
        if reasons:
            bad.append(Issue(f"{url} ({', '.join(reasons)})", url=url))
    return bad


# R9 ------------------------------------------------------------------------------------------------
def snippet_eligible(ctx: Context) -> List[Issue]:
    """No indexable page opts out of snippets: only snippet-eligible pages can be linked from AI answers."""
    issues = []
    block_sections = ctx.params("R9").get("data_nosnippet") == "block"
    for url, page in ctx.site.indexable.items():
        d = page.data
        if re.search(r"nosnippet|max-snippet\s*:\s*0\b", d.robots_directives):
            issues.append(Issue(f"{url} (blocks snippets)", url=url))
        elif d.has_data_nosnippet and block_sections:
            issues.append(Issue(f"{url} (sections excluded by data-nosnippet)", url=url))
        elif d.has_data_nosnippet:
            issues.append(Issue(f"{url} (review sections excluded by data-nosnippet)", advisory=True, url=url))
    return issues


# R10 -----------------------------------------------------------------------------------------------
def text_content(ctx: Context) -> List[Issue]:
    """What matters is text: one visible h1, a minimum of words of its own, and an alt attribute on every image.

    Menus, header, footer and asides do not count as words: they are the same on every page, and a template with a
    long menu would make an empty page look full."""
    minimum = ctx.params("R10")["min_words"]

    def judge(url, page):
        d, reasons = page.data, []
        if not d.h1:
            reasons.append("no h1")
        elif not any(d.h1):
            reasons.append("empty h1")
        elif d.h1_hidden >= len(d.h1):
            reasons.append("the h1 is hidden")
        n = len(words(d.content_text))
        if n < minimum and not is_author_page(ctx, url):  # R11 has its own minimum for those
            reasons.append(f"{n} words of its own, minimum {minimum}")
        if d.images_without_alt:
            reasons.append(f"{d.images_without_alt} img without alt")
        return reasons
    issues = _per_page(ctx.site.indexable, judge)
    several = [f"{u} ({len(p.data.h1)} h1)" for u, p in ctx.site.indexable.items() if len(p.data.h1) > 1]
    return issues + [advisory(i.message) for i in summarize(several)]


# R11 -----------------------------------------------------------------------------------------------
def is_author_page(ctx: Context, url: str) -> bool:
    cfg = ctx.config["author"]
    section = cfg.get("pages")
    return url == cfg.get("page") or bool(section and url.startswith(section) and url != section)


def article_authors(art: dict) -> List[dict]:
    """The usable authors of an article: objects with a name or an @id."""
    authors = art.get("author")
    authors = authors if isinstance(authors, list) else [authors]
    return [a for a in authors if isinstance(a, dict) and (a.get("name") or a.get("@id"))]


def authorship(ctx: Context) -> List[Issue]:
    """Every article names its author in JSON-LD and on the page, and links from its body to an author page that says
    something (a link in the site menu or footer does not count; one in the header or an aside of the article does).

    One author: author.name + author.page. Several: author.pages, the section where author pages live; each article
    is then held to the names in its own JSON-LD."""
    cfg = ctx.config["author"]
    name, author_page, section = cfg.get("name"), cfg.get("page"), cfg.get("pages")
    types = ctx.config["article_types"]
    linked = set()

    def judge(url, page):
        art = article_of(page, types)
        if art is None:
            return _unreadable_article(page, types)
        reasons = []
        authors = article_authors(art)
        if not authors:
            reasons.append("no author in JSON-LD")
        names = [name] if name else [html.unescape(str(a["name"])) for a in authors if a.get("name")] if section else []
        if any(n not in page.data.text for n in names):
            reasons.append("author name not visible")
        targets = {ctx.config.site_path(h, url) for h in page.data.byline_links}
        if author_page:
            found = targets & {author_page}
        elif section:
            found = {t for t in targets if t and t.startswith(section) and t != section}
        else:
            return reasons
        linked.update(found)
        if not found:
            reasons.append(f"no byline link to {author_page or section}")
        return reasons
    issues = _per_page(ctx.site.indexable, judge)
    return issues + _author_pages(ctx, linked)


def _author_pages(ctx: Context, linked) -> List[Issue]:
    """The page behind the byline exists, is indexable and says who the author is."""
    minimum = ctx.params("R11")["min_author_words"]
    bad, no_schema = [], []
    for url in sorted(linked):
        page = ctx.site.pages.get(url)
        if page is None:
            bad.append(f"author page {url} does not exist")
            continue
        n = len(words(page.data.content_text))
        if not page.indexable:
            bad.append(f"author page {url} is noindex")
        if n < minimum:
            bad.append(f"author page {url} has {n} words of its own, minimum {minimum}")
        if not any(_has_person(o) for o in page.data.jsonld):
            no_schema.append(f"author page {url} has no Person in its JSON-LD")
    return summarize(bad) + [advisory(i.message) for i in summarize(no_schema)]


def _has_person(obj) -> bool:
    main = obj.get("mainEntity")
    return "Person" in types_of(obj) or (isinstance(main, dict) and "Person" in types_of(main))


def _unreadable_article(page: Page, article_types) -> List[str]:
    """A broken block hides the article from every other check: say so instead of skipping the page."""
    pattern = re.compile(r'"(' + "|".join(map(re.escape, article_types)) + r')"')
    if any(pattern.search(raw) for _, raw in page.data.jsonld_broken):
        return ["its article JSON-LD does not parse"]
    return []


# R16 -----------------------------------------------------------------------------------------------
def valid_jsonld(ctx: Context) -> List[Issue]:
    """Every JSON-LD block parses. An invalid one is dropped whole, and nothing on the page shows it."""
    def judge(url, page):
        return [error for error, _ in page.data.jsonld_broken]
    return _per_page(ctx.site.indexable, judge)


# R12 -----------------------------------------------------------------------------------------------
def parse_date(value) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def sitemap_lastmods(sitemap: str, site_url: str) -> Dict[str, str]:
    """{path: lastmod} for each <url> entry of the sitemap that has a lastmod."""
    out = {}
    for block in re.findall(r"<url>(.*?)</url>", sitemap, re.S):
        loc = re.search(r"<loc>\s*([^<]+?)\s*</loc>", block)
        mod = re.search(r"<lastmod>\s*([^<]+?)\s*</lastmod>", block)
        if loc and mod:
            out[site_path(loc.group(1), site_url) or loc.group(1)] = mod.group(1)
    return out


def honest_dates(ctx: Context) -> List[Issue]:
    """datePublished <= dateModified <= today, and the sitemap lastmod equals dateModified."""
    sitemap = ctx.site.read("sitemap.xml")
    if sitemap is None:
        return [Issue("sitemap.xml is missing")]
    lastmod = sitemap_lastmods(sitemap, ctx.config.site_url)
    types = ctx.config["article_types"]

    def judge(url, page):
        if excluded(ctx, "R12", url):
            return []
        art = article_of(page, types)
        if art is None:
            return _unreadable_article(page, types)
        pub, mod = parse_date(art.get("datePublished")), parse_date(art.get("dateModified"))
        if pub is None or mod is None:
            return ["missing datePublished or dateModified"]
        reasons = []
        if mod < pub:
            reasons.append("dateModified before datePublished")
        if mod > ctx.today:
            reasons.append("dateModified in the future")
        if url not in lastmod:
            reasons.append("no lastmod in sitemap")
        elif parse_date(lastmod[url]) != mod:
            reasons.append(f"sitemap lastmod {lastmod[url][:10]} != dateModified {mod}")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R13 -----------------------------------------------------------------------------------------------
def prose_sources(ctx: Context) -> Dict[str, Page]:
    """The pages whose links count: guides and articles, minus `exclude_sources`."""
    excluded = tuple(ctx.params("R13")["exclude_sources"])
    return {u: p for u, p in ctx.site.indexable.items() if not u.startswith(excluded) and _has_prose(ctx, u, p)}


def inbound_anchors(ctx: Context, targets) -> Dict[str, Dict[str, List[str]]]:
    """{target: {source page: texts of its prose links to it}}, from other guides and articles only."""
    found: Dict[str, Dict[str, List[str]]] = {t: {} for t in targets}
    for source, page in prose_sources(ctx).items():
        for href, text in page.data.prose_anchors:
            target = ctx.config.site_path(href, source)
            if target in found and target != source:
                found[target].setdefault(source, []).append(text)
    return found


def _plain(s: str) -> str:
    return " ".join(re.findall(r"\w+", normalize(s)))


def is_generic(ctx: Context, text: str) -> bool:
    """A link text that says nothing about the page it leads to: empty, or one of `generic_anchors`."""
    return _plain(text) in {"", *map(_plain, ctx.params("R13")["generic_anchors"])}


def _has_prose(ctx: Context, url: str, page: Page) -> bool:
    """Guides and articles carry prose links; the home page and section indexes are navigation."""
    return ctx.config.is_guide(url) or article_of(page, ctx.config["article_types"]) is not None


def inbound_links(ctx: Context) -> List[Issue]:
    """Each guide receives at least `min_inbound` links from the prose of other pages (menus, footers and
    related-links blocks do not count). A guide whose links all say "this guide" or "here" only warns."""
    minimum = ctx.params("R13")["min_inbound"]
    targets = ctx.new_paths or [u for u in ctx.site.indexable if ctx.config.is_guide(u)]
    found = inbound_anchors(ctx, targets)
    bad = [f"{u} gets {len(s)} prose link(s), minimum {minimum}" for u, s in found.items() if len(s) < minimum]
    vague = []
    for u, sources in found.items():
        texts = [t for ts in sources.values() for t in ts]
        if texts and all(is_generic(ctx, t) for t in texts):
            shown = ", ".join(f"'{t}'" for t in sorted(set(texts)))
            vague.append(f"{u}: no link to it says what it is about ({shown})")
    return summarize(bad) + [advisory(i.message) for i in summarize(vague)]


# R29 -----------------------------------------------------------------------------------------------
def anchor_conflicts(ctx: Context) -> List[Issue]:
    """One link text in the prose leads to one page: the same words pointing at two pages tell a crawler that
    both are about the same thing. Translations of one page (hreflang alternates) count as one page. Generic texts
    are R13's; links to pages that are not indexable are R18's."""
    pages_by_text: Dict[str, Dict[str, int]] = {}
    shown: Dict[str, str] = {}
    for source, page in prose_sources(ctx).items():
        for href, text in page.data.prose_anchors:
            target = ctx.config.site_path(href, source)
            if target is None or target == source or target not in ctx.site.indexable or is_generic(ctx, text):
                continue
            key = _plain(text)
            shown.setdefault(key, " ".join(text.split()))
            counts = pages_by_text.setdefault(key, {})
            counts[target] = counts.get(target, 0) + 1
    def one_page(url):
        page = ctx.site.indexable[url]
        return min({url, *(ctx.config.site_path(h, url) or url for _, h in page.data.hreflang if h)})

    bad = []
    for key, counts in sorted(pages_by_text.items(), key=lambda kv: -sum(kv[1].values())):
        if len({one_page(u) for u in counts}) > 1:
            where = ", ".join(f"{u} ({n})" for u, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
            bad.append(f"'{shown[key]}' leads to {len(counts)} pages: {where}")
    return summarize(bad)


# R14 -----------------------------------------------------------------------------------------------
def first_sentence(text: str) -> str:
    return _FIRST_SENTENCE.split(text, maxsplit=1)[0]


def answer_first(ctx: Context) -> List[Issue]:
    """Each guide opens with its answer: the first sentence after the h1 is short and not filler."""
    p = ctx.params("R14")
    filler = re.compile(r"^\s*(" + "|".join(re.escape(f) for f in p["filler_openers"]) + r")\b", re.I) \
        if p["filler_openers"] else None
    answer_class = p.get("answer_class")

    def judge(url, page):
        if not ctx.config.is_guide(url) or not page.data.h1:
            return []
        para = page.data.first_paragraph
        if para is None:
            return ["no paragraph after the h1"]
        cls, text = para
        reasons = []
        if answer_class and answer_class not in cls.split():
            reasons.append(f"first paragraph lacks class '{answer_class}'")
        n = len(first_sentence(text).split())
        if n > p["max_first_sentence_words"]:
            reasons.append(f"first sentence has {n} words, max {p['max_first_sentence_words']}")
        if filler and filler.search(text):
            reasons.append("opens with filler")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R15 -----------------------------------------------------------------------------------------------
def home_sameas(pages: Dict[str, Page]) -> Optional[List[str]]:
    """sameAs URLs of the home page's Organization, or None if there is no Organization."""
    home = pages.get("/")
    if home is None:
        return None
    for obj in home.data.jsonld:
        if "Organization" in types_of(obj):
            s = obj.get("sameAs", [])
            return [s] if isinstance(s, str) else [x for x in s if isinstance(x, str)]
    return None


def entity(ctx: Context) -> List[Issue]:
    """The home page declares the Organization with sameAs links to the brand's own profiles."""
    p = ctx.params("R15")
    sameas = home_sameas(ctx.site.pages)
    if sameas is None:
        return [Issue("the home page has no Organization in its JSON-LD")]
    n = len([u for u in sameas if u.startswith("https://")])
    if n < p["min_sameas"]:
        return [Issue(f"Organization has {n} https sameAs link(s), minimum {p['min_sameas']}")]
    if n < p["target_sameas"]:
        return [advisory(f"Organization has {n} sameAs link(s); target {p['target_sameas']} (add real profiles only)")]
    return []
