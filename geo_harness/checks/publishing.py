"""G1-G3: publish gates. They stop a deploy that would ship less site than is already live."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import List, Optional, Set

from ..core import Context, Issue, summarize
from ..site import Page
from ..urls import normalize_path, site_path
from .head import canonical_elsewhere


def sitemap_urls(sitemap: str, site_url: str) -> Set[str]:
    """Site paths in the sitemap. A URL on another host is kept whole, so it shows up as not on disk."""
    return {site_path(u, site_url) or u.strip() for u in re.findall(r"<loc>([^<]+)</loc>", sitemap)}


def _sitemap(ctx: Context):
    text = ctx.site.read("sitemap.xml")
    return None if text is None else sitemap_urls(text, ctx.config.site_url)


def sitemap_matches_disk(ctx: Context) -> List[Issue]:
    """G1: the sitemap lists exactly the indexable pages on disk, no more and no fewer. A page whose canonical is
    another page does not have to be listed."""
    listed = _sitemap(ctx)
    if listed is None:
        return [Issue("sitemap.xml is missing")]
    on_disk = set(ctx.site.indexable)
    noindex = set(ctx.site.pages) - on_disk
    issues = [f"missing from sitemap: {u}" for u in sorted(on_disk - listed)
              if not canonical_elsewhere(ctx, u)]
    for u in sorted(listed - on_disk):
        pretty = _pretty_file(ctx, u)
        if pretty is not None:
            if not Page(u, pretty).indexable:
                issues.append(f"in sitemap but noindex: {u} ({pretty.name})")
            continue
        issues.append(f"in sitemap but {'noindex' if u in noindex else 'not on disk'}: {u}")
    return summarize(issues)


def _pretty_file(ctx: Context, path: str):
    """Cloudflare Pages, Netlify and Vercel serve /a from a.html as well as from a/index.html. Only a sitemap entry
    is looked up this way: those files are not pages for the other rules (they are often printables or fragments)."""
    rel = path.strip("/")
    if not rel or not path.startswith("/") or rel.endswith(".html"):
        return None
    f = ctx.site.root / f"{rel}.html"
    return f if f.is_file() else None


def no_noindex_in_sitemap(ctx: Context) -> List[Issue]:
    """G2: no page in the sitemap carries a noindex robots meta."""
    listed = _sitemap(ctx)
    if listed is None:
        return [Issue("sitemap.xml is missing")]
    clash = sorted(u for u, p in ctx.site.pages.items() if u in listed and not p.indexable)
    return summarize([f"{u} is in the sitemap and has noindex" for u in clash])


def read_inventory(ctx: Context) -> Optional[Set[str]]:
    """The list of paths that are live today: a local file or a URL, one path per line."""
    source = ctx.params("G3").get("inventory")
    if not source:
        return None
    if source.startswith(("http://", "https://")):
        if ctx.fetch is None:
            raise RuntimeError("G3 inventory is a URL but no fetcher is available")
        text = ctx.fetch(source)
    else:
        path = ctx.config.path(source)
        if not path.exists():
            raise FileNotFoundError(f"inventory {path} does not exist")
        text = path.read_text(encoding="utf-8")
    return {normalize_path(ln.strip()) for ln in text.splitlines() if ln.strip().startswith("/")}


def inventory_lines(ctx: Context) -> List[str]:
    """What a good deploy should leave behind for the next one to compare against."""
    return sorted(ctx.site.indexable)


def no_page_disappears(ctx: Context) -> List[Issue]:
    """G3: every page that is live today still exists in what is about to be published."""
    live = read_inventory(ctx)
    if live is None:
        return [Issue("no inventory configured (rules.G3.inventory): cannot tell what is live today")]
    if not live:
        if ctx.params("G3").get("first_publish") is True:
            return []
        if ctx.fetch:
            origin = ctx.config.site_url.rstrip("/")
            try:
                root = ET.fromstring(ctx.fetch(origin + "/sitemap.xml"))
                if root.tag.split("}")[-1] == "urlset":
                    for loc in root.findall("{*}url/{*}loc"):
                        path = site_path((loc.text or "").strip(), ctx.config.site_url)
                        if path:
                            live.add(path)
            except (RuntimeError, OSError, ET.ParseError):
                pass
        if not live:
            return [Issue("empty inventory and no usable live sitemap; cannot verify published pages")]
    gone = sorted(live - set(ctx.site.pages))
    hidden = sorted(live.intersection(ctx.site.pages) - set(ctx.site.indexable))
    return ([Issue(f"would 404: {u}", url=u) for u in gone]
            + [Issue(f"previously indexable page now has noindex: {u}", url=u) for u in hidden])
