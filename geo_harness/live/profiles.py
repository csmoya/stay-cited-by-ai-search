"""L2: the brand's profiles elsewhere exist, name it, link back, and match the home page's sameAs.

"One name, one address": when profiles contradict each other an engine cannot tell they are the same entity.
The site links to each profile from its JSON-LD (sameAs) and each profile links back. Sites that block bots
(401, 403, 429, 999) are reported as "not checkable", not as failures.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple
from urllib.parse import urlparse

from . import http

BLOCKS_BOTS = (401, 403, 429, 999)


@dataclass
class ProfileReport:
    id: str
    url: str
    kind: str
    status: int
    problems: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    rels: List[str] = field(default_factory=list)
    checkable: bool = True
    url_as_text: bool = False

    @property
    def links_back(self) -> bool:
        """An <a> to the site, or the URL in API data (a JSON endpoint stands in for a page that blocks bots)."""
        return bool(self.rels) or self.url_as_text

    @property
    def follow(self) -> str:
        if not self.rels:
            return "URL in the data, no <a>" if self.url_as_text else "no link to the site"
        return "follow" if any("nofollow" not in r for r in self.rels) else "nofollow"


def link_rels(html: str, domain: str) -> List[str]:
    """rel of every <a> whose href points at `domain` (with or without www). '' means a plain followed link."""
    out = []
    for tag in re.findall(r"<a\b[^>]*>", html, re.I):
        href = re.search(r"""href\s*=\s*["']([^"']+)""", tag, re.I)
        if href and re.match(rf"https?://(www\.)?{re.escape(domain)}([/?#:]|$)", href.group(1), re.I):
            rel = re.search(r"""rel\s*=\s*["']([^"']*)""", tag, re.I)
            out.append(rel.group(1).strip().lower() if rel else "")
    return out


def url_in_text(text: str, domain: str) -> bool:
    """The site's URL written out (a JSON API, a plain-text field) even when no <a> points at it."""
    return bool(re.search(rf"https?:\\?/\\?/(www\.)?{re.escape(domain)}(?![\w.-])", text, re.I))


def analyze(text: str, brand: str, domain: str, confused_with=()) -> Tuple[List[str], List[str], List[str]]:
    """(problems, notes, rels) for one profile page."""
    low = text.lower()
    problems, notes = [], []
    if brand.lower() not in low:
        problems.append(f"does not name {brand}")
    if domain.lower() not in low:
        problems.append(f"does not mention {domain}")
    for other in confused_with:
        if other.lower() in low:
            notes.append(f"mentions {other}: check it says it is a different thing")
    return problems, notes, link_rels(text, domain)


def compare_sameas(home_sameas: List[str], profiles: List[dict]) -> List[str]:
    expected = {p.get("sameas", p["url"]) for p in profiles if p.get("type") == "sameAs"}
    out = [f"{u} is a sameAs profile in geo.json but missing from the home page sameAs" for u in sorted(expected - set(home_sameas))]
    out += [f"{u} is in the home page sameAs but not listed in geo.json" for u in sorted(set(home_sameas) - expected)]
    return out


def _read(url: str) -> Tuple[int, str]:
    status, body = http.get(url)
    return status, body.decode("utf-8", "replace")


def check(config, read: Callable[[str], Tuple[int, str]] = _read,
          home_sameas: Optional[List[str]] = None) -> Tuple[List[ProfileReport], List[str]]:
    brand, confused = config.brand, config["site"].get("confused_with", [])
    domain = urlparse(config.site_url).netloc
    domain = domain[4:] if domain.startswith("www.") else domain
    profiles = config["live"]["profiles"]
    reports = []
    for p in profiles:
        status, text = read(p["url"])
        r = ProfileReport(p["id"], p["url"], p.get("type", "directory"), status)
        if status in BLOCKS_BOTS:
            r.checkable = False
        elif status != 200:
            r.problems.append(f"answers {status}" if status else "does not answer")
        else:
            r.problems, r.notes, r.rels = analyze(text, brand, domain, confused)
            r.url_as_text = not r.rels and url_in_text(text, domain)
        reports.append(r)
    cross = compare_sameas(home_sameas, profiles) if home_sameas is not None else []
    return reports, cross
