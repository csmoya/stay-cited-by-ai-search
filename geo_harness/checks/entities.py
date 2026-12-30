"""R24-R26: the site describes one entity once, backs its claims with sources, and its JSON-LD says what the page shows.

An answer engine joins what pages say about a brand into one entity. Two @ids for one organization, a reference to an
@id nobody defines, or markup that claims text the reader cannot see make that join harder or wrong.
"""
from __future__ import annotations

import re
from typing import Dict, Iterator, List, Set, Tuple
from urllib.parse import urlsplit

from ..core import Context, Issue
from ..extract import types_of
from ..site import Page
from .pages import _has_prose, _per_page, article_of, excluded, home_sameas, is_author_page
from .titles import normalize

_ENTITY_TYPES = {"Organization", "Corporation", "LocalBusiness", "OnlineBusiness", "NGO", "Person"}


def _nodes(obj) -> Iterator[dict]:
    """Every object in a JSON-LD tree, nested ones included."""
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _nodes(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _nodes(value)


def _logo(node: dict) -> str:
    logo = node.get("logo")
    if isinstance(logo, dict):
        logo = logo.get("url") or logo.get("contentUrl") or logo.get("@id")
    return logo.strip() if isinstance(logo, str) else ""


def _plain(s: str) -> str:
    return " ".join(re.findall(r"\w+", normalize(s)))


def _is_page(ctx: Context, nid: str) -> bool:
    """An @id without a fragment that is a page of the site: the page itself is the definition (translations point
    at each other this way)."""
    return "#" not in nid and ctx.config.site_path(nid) in ctx.site.pages


# R24 -----------------------------------------------------------------------------------------------
def entity_graph(ctx: Context) -> List[Issue]:
    """Across the site, every @id of its own is defined, keeps one type and one logo, and one organization or person
    is published under one @id. Only @ids on the site's own host are held to this: a Wikidata @id is a link, not a
    definition the site owes."""
    typed: Dict[str, Set[Tuple[str, ...]]] = {}      # @id -> each type set it was given
    defined: Set[str] = set()
    logos: Dict[str, Set[str]] = {}
    ids_of_name: Dict[str, Set[str]] = {}            # entity name -> @ids it was published under
    referenced: Dict[str, str] = {}                  # @id -> first page that points at it
    for url, page in ctx.site.indexable.items():
        for node in (n for top in page.data.jsonld for n in _nodes(top)):
            nid = node.get("@id")
            if not isinstance(nid, str) or not nid.startswith(("http://", "https://")):
                continue
            if ctx.config.site_path(nid) is None:
                continue
            types = tuple(sorted(t for t in types_of(node) if isinstance(t, str)))
            if types:
                typed.setdefault(nid, set()).add(types)
            if set(node) - {"@id", "@type"}:  # more than a pointer
                defined.add(nid)
                if _logo(node):
                    logos.setdefault(nid, set()).add(_logo(node))
                name = node.get("name")
                if isinstance(name, str) and set(types) & _ENTITY_TYPES and _plain(name):
                    ids_of_name.setdefault(_plain(name), set()).add(nid)
            else:
                referenced.setdefault(nid, url)
    issues = [Issue(f"{nid} is referenced on {where} but never defined", url=where)
              for nid, where in sorted(referenced.items()) if nid not in defined and not _is_page(ctx, nid)]
    issues += [Issue(f"{nid} is typed {' and '.join('/'.join(t) for t in sorted(ts))} on different pages")
               for nid, ts in sorted(typed.items()) if len(ts) > 1]
    issues += [Issue(f"{nid} has {len(ls)} logos: {', '.join(sorted(ls))}") for nid, ls in sorted(logos.items())
               if len(ls) > 1]
    issues += [Issue(f"'{name}' is published under {len(ids)} @ids: {', '.join(sorted(ids))}")
               for name, ids in sorted(ids_of_name.items()) if len(ids) > 1]
    return issues


# R25 -----------------------------------------------------------------------------------------------
def cited_sources(ctx: Context) -> List[Issue]:
    """Each guide and article links from its prose to at least `min_sources` outside sources. Links to the brand's
    own profiles (the home page's sameAs) are not sources. Pages under a prefix in `exclude` are not judged."""
    minimum = ctx.params("R25")["min_sources"]
    own = {urlsplit(u).hostname for u in home_sameas(ctx.site.pages) or []}
    own.add(urlsplit(ctx.config.site_url).hostname)

    def judge(url, page):
        if excluded(ctx, "R25", url) or is_author_page(ctx, url) or not _has_prose(ctx, url, page):
            return []
        hosts = set()
        for href, _ in page.data.prose_anchors:
            u = urlsplit(href.strip())
            if u.scheme in ("http", "https") and u.hostname and u.hostname not in own:
                hosts.add(u.hostname)
        n = len(hosts)
        return [] if n >= minimum else [f"links to {n} outside source(s), minimum {minimum}"]
    return _per_page(ctx.site.indexable, judge)


# R26 -----------------------------------------------------------------------------------------------
def _visible(page: Page, text) -> bool:
    return isinstance(text, str) and _plain(text) in _plain(page.data.text)


def markup_matches_page(ctx: Context) -> List[Issue]:
    """What the JSON-LD claims a reader can also read: an article's headline, a product's name and every question of
    a FAQPage. Search engines document that markup must describe visible content."""
    types = ctx.config["article_types"]

    def judge(url, page):
        reasons = []
        art = article_of(page, types)
        if art is not None and art.get("headline") and not _visible(page, art["headline"]):
            reasons.append(f"headline '{art['headline']}' is not on the page")
        for obj in page.data.jsonld:
            kinds = types_of(obj)
            if "Product" in kinds and obj.get("name") and not _visible(page, obj["name"]):
                reasons.append(f"product name '{obj['name']}' is not on the page")
            if "FAQPage" in kinds:
                questions = obj.get("mainEntity")
                questions = questions if isinstance(questions, list) else [questions]
                names = [q.get("name") for q in questions if isinstance(q, dict) and q.get("name")]
                hidden = [n for n in names if not _visible(page, n)]
                if hidden:
                    reasons.append(f"{len(hidden)} FAQ question(s) not on the page")
        return reasons
    return _per_page(ctx.site.indexable, judge)
