"""T2: two pages of the same site should not answer the same search.

Compares title, h1 and target query of every guide, and of the planned ones (`planned` in geo.json: a JSON
list of {"path", "title", "h1"} for pages written but not published yet, so a clash shows before the day it goes out). Words are weighted by how rare they are on the site
(inverse document frequency), so the brand name or the site's main topic counts for little and specific words
count for a lot. Pages only compete when they share a language and name the same entities (products, tools), or
when one of them names none: "see what X remembers" and "see what Y remembers" do not compete.

It measures text similarity, not lost traffic. The real test is search console data by page and query.
"""
from __future__ import annotations

import itertools
import json
import math
import re
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from ..core import Context, Issue, advisory
from .titles import clean_title, content_words


@dataclass
class Candidate:
    url: str
    title: str
    query: str
    lang: Optional[str]
    words: Set[str]
    entities: Set[str]
    question: str


def leading_question(title: str) -> str:
    """The part of the title before '?' or ':' (e.g. 'Does X have memory'), as content words."""
    head = re.split(r"[?:¿]\s", title.lstrip("¿").strip())[0]
    return " ".join(content_words(head))


def candidates(ctx: Context) -> Dict[str, Candidate]:
    entities = {e.lower() for e in ctx.config["entities"]}
    queries, suffix = ctx.config["target_queries"], ctx.config["title_suffix"]
    out = {}
    for url, page in ctx.site.indexable.items():
        if not ctx.config.is_guide(url):
            continue
        title = clean_title(page.data.title, suffix)
        query = queries.get(url, "")
        words = set(content_words(" ".join([title, *page.data.h1, query])))
        out[url] = Candidate(url, title, query, ctx.config.lang_of(url), words, words & entities,
                             leading_question(title))
    for item in planned(ctx):
        url = ctx.config.site_path(item["path"]) or item["path"]
        if url in out or not ctx.config.is_guide(url):
            continue
        title, query = clean_title(item["title"], suffix), queries.get(url, "")
        words = set(content_words(" ".join([title, item.get("h1", ""), query])))
        out[url] = Candidate(url, title, query, ctx.config.lang_of(url), words, words & entities,
                             leading_question(title))
    return out


def planned(ctx: Context) -> List[dict]:
    """Pages written but not published, from the file `planned` names. Each needs a path and a title."""
    if not ctx.config["planned"]:
        return []
    items = json.loads(ctx.config.path(ctx.config["planned"]).read_text(encoding="utf-8"))
    bad = [x for x in items if not (isinstance(x, dict) and x.get("path") and x.get("title"))]
    if bad:
        raise ValueError(f'planned entries are {{"path", "title", "h1"}}, not {json.dumps(bad[0])}')
    return items


class Comparator:
    def __init__(self, pages: Dict[str, Candidate], reviewed: Set[FrozenSet[str]], block_at: float, warn_at: float):
        self.pages, self.reviewed = pages, reviewed
        self.block_at, self.warn_at = block_at, warn_at
        df: Dict[str, int] = {}
        for c in pages.values():
            for w in c.words - c.entities:
                df[w] = df.get(w, 0) + 1
        n = max(len(pages), 1)
        # +1 so a word shared by every page still weighs a little and similarity stays defined
        self.idf = {w: math.log((n + 1) / k) for w, k in df.items()}

    def similarity(self, a: str, b: str) -> float:
        A = self.pages[a].words - self.pages[a].entities
        B = self.pages[b].words - self.pages[b].entities
        union = sum(self.idf[w] for w in A | B)
        return sum(self.idf[w] for w in A & B) / union if union else 0.0

    def comparable(self, a: str, b: str) -> bool:
        pa, pb = self.pages[a], self.pages[b]
        return pa.lang == pb.lang and (pa.entities == pb.entities or not pa.entities or not pb.entities)

    def clash(self, a: str, b: str) -> Optional[Tuple[str, str]]:
        """('block' | 'warn', reason) or None."""
        if frozenset((a, b)) in self.reviewed:
            return None
        pa, pb = self.pages[a], self.pages[b]
        if pa.query and pa.query.lower() == pb.query.lower():
            return "block", f"same target query '{pa.query}'"
        if not self.comparable(a, b):
            return None
        if pa.question and pa.question == pb.question and len(pa.question.split()) >= 2:
            return "block", f"same leading question '{pa.question}'"
        s = self.similarity(a, b)
        shared = " ".join(sorted((pa.words & pb.words) - pa.entities))
        if s >= self.block_at:
            return "block", f"similarity {s:.2f} (shared: {shared})"
        if s >= self.warn_at:
            return "warn", f"similarity {s:.2f} (shared: {shared})"
        return None


def reviewed_pairs(ctx: Context) -> Set[FrozenSet[str]]:
    return {frozenset(x["pair"]) for x in ctx.config["reviewed_pairs"] if isinstance(x, dict) and "pair" in x}


def clashes(ctx: Context) -> List[Tuple[str, str, str, str]]:
    """(level, a, b, reason) for every competing pair; with new paths, only pairs that involve them."""
    p = ctx.params("T2")
    pages = candidates(ctx)
    comp = Comparator(pages, reviewed_pairs(ctx), p["block_at"], p["warn_at"])
    if ctx.new_paths:
        pairs = [(a, b) for a in ctx.new_paths if a in pages for b in sorted(pages) if b != a]
    else:
        pairs = list(itertools.combinations(sorted(pages), 2))
    out = []
    for a, b in pairs:
        hit = comp.clash(a, b)
        if hit:
            out.append((hit[0], a, b, hit[1]))
    return sorted(out, key=lambda x: (x[0] != "block", x[1], x[2]))


def cannibalization(ctx: Context) -> List[Issue]:
    issues = []
    for level, a, b, reason in clashes(ctx):
        msg = f"{a} <-> {b}: {reason}"
        issues.append(Issue(msg) if level == "block" else advisory(msg))
    return issues
