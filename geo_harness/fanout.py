"""What the engines typed into their search box for each question, against the title and paragraphs of your page.

An engine turns one question into its own searches and words them differently almost every time, so the wordings are
grouped by the words they share and what counts is in how many answers a group comes back. Your page is then compared
with the groups that repeat. The comparison is of words, plurals aside: it cannot see a synonym, so "missing" means
"read it", never "add this word". It suggests reading a title or one paragraph, not a new section or page per search.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Set

from . import panel
from .checks.titles import clean_title, content_words
from .core import Context
from .queries import _guide_for

SAME = 0.5     # share of words two searches need in common to be one group
COVERED = 2 / 3  # share of a group's words one paragraph needs to count as answering it
REPEATS = 2    # answers a group has to appear in: a search seen once is mostly chance


def meaning(text: str) -> Set[str]:
    """The words that say what a search is about: no stopwords, accents, plurals or years."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in content_words(text) if not re.fullmatch(r"20\d\d", w)}


def group(answers: List[List[str]]) -> List[dict]:
    """Searches of several answers, grouped. Each group: its words, its wordings and in how many answers it appears."""
    seen: Dict[str, Set[int]] = {}
    for i, searches in enumerate(answers):
        for q in searches:
            seen.setdefault(q, set()).add(i)
    groups: List[dict] = []
    for q, where in sorted(seen.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        words = meaning(q)
        if not words:
            continue
        near = max(groups, key=lambda g: len(words & g["words"]) / len(words | g["words"]), default=None)
        if near and len(words & near["words"]) / len(words | near["words"]) >= SAME:
            near["wordings"].append(q)
            near["_in"] |= where
        else:
            groups.append({"words": words, "wordings": [q], "_in": set(where)})
    for g in groups:
        g["answers"] = len(g.pop("_in"))
        # What most wordings say is the subject; a word of one wording is that wording's.
        count = Counter(w for q in g["wordings"] for w in meaning(q))
        g["words"] = {w for w, n in count.items() if 2 * n > len(g["wordings"])} or g["words"]
    return sorted(groups, key=lambda g: (-g["answers"], g["wordings"][0]))


def _page_for(ctx: Context, rows: List[dict], expected: Optional[str], titles: Dict[str, str]) -> tuple:
    if expected:
        return ctx.config.site_path(expected) or expected, "expected"
    own = panel.own_domains_of(ctx.config["panel"], ctx.config.site_url)
    found = Counter(ctx.config.site_path(u) for r in rows for u in panel.split_list(r.get("retrieved")) if panel.is_own(u, own))
    found = [u for u, _ in found.most_common() if u in ctx.site.indexable]
    if found:
        return found[0], "retrieved"
    return _guide_for(rows[0].get("prompt", ""), ctx.config["target_queries"], titles, ctx.config.also_queries)


def review(ctx: Context, rows: Iterable[dict]) -> List[dict]:
    questions: Dict[str, List[dict]] = {}
    for r in rows:
        if r.get("queries") and not panel.is_brand(r):
            questions.setdefault(panel.question(r), []).append(r)
    pages = ctx.site.indexable
    titles = {u: clean_title(p.data.title, ctx.config["title_suffix"]) for u, p in pages.items() if ctx.config.is_guide(u)}
    expected = {str(p["id"]): p.get("expected_page") for p in ctx.config["panel"]["prompts"]}
    out = []
    for pid, rs in sorted(questions.items()):
        url, how = _page_for(ctx, rs, expected.get(pid), titles)
        page = pages.get(url)
        item = {"prompt_id": pid, "prompt": rs[0].get("prompt", ""), "answers": len(rs), "page": url, "match": how,
                "in_build": page is not None, "groups": [], "seen_once": 0}
        title = clean_title(page.data.title, ctx.config["title_suffix"]) if page else ""
        blocks = [" ".join(b.split()) for b in page.data.prose_blocks] if page else []
        for g in group([panel.search_queries(r) for r in rs]):
            if g["answers"] < REPEATS:
                item["seen_once"] += 1
                continue
            words = g["words"]
            entry = {"answers": g["answers"], "wordings": g["wordings"], "words": sorted(words)}
            if page:
                best = max(blocks, key=lambda b: len(words & meaning(b)), default="")
                have = words & meaning(best)
                entry.update(title_lacks=sorted(words - meaning(title)), paragraph=best if have else "",
                             paragraph_lacks=sorted(words - have), covered=len(have) >= COVERED * len(words))
            item["groups"].append(entry)
        item["title"] = title
        out.append(item)
    return out


def format_review(data: List[dict]) -> str:
    if not data:
        return "No searches recorded: `panel collect` fills the queries column from version 0.6.0 on."
    lines = []
    for q in data:
        lines.append(f"{q['prompt_id']} · {q['prompt']} · {q['answers']} answer(s) that searched")
        if not q["page"]:
            lines.append("    page: none of yours fits this question")
        else:
            sure = "" if q["match"] in ("expected", "target", "retrieved") else "  (matched by its title: confirm it)"
            lines.append(f"    page: {q['page']}" + (f"  '{q['title']}'{sure}" if q["in_build"] else "  (not in the build)"))
        for i, g in enumerate(q["groups"]):
            more = f"  (+{len(g['wordings']) - 1} wording(s))" if len(g["wordings"]) > 1 else ""
            lines.append(f"  {g['answers']:>3}  {g['wordings'][0]}{more}")
            if "covered" not in g:
                continue
            if i == 0 and g["title_lacks"]:  # one title: only the search that repeats most is held against it
                lines.append(f"       title does not say: {', '.join(g['title_lacks'])}")
            if g["covered"]:
                lines.append("       a paragraph already covers it")
            elif g["paragraph"]:
                lines.append(f"       closest paragraph does not say: {', '.join(g['paragraph_lacks'])}")
                lines.append(f"         {g['paragraph'][:140]}")
            else:
                lines.append("       no paragraph is about this")
        if q["seen_once"]:
            lines.append(f"       {q['seen_once']} more search(es) seen in one answer only: ignore them for now")
        lines.append("")
    lines.append("Read before changing: a synonym already on the page counts. Improve the title or one paragraph; do not "
                 "write a page or a section per search.")
    return "\n".join(lines)
