"""C1: does each priority topic answer the sub-questions an AI engine fans out to?

AI search features split one question into several smaller searches (cost, privacy, how-to, limits,
alternatives...) and pick sources per sub-question. Covering more of them has not been shown to earn more
citations, so a gap is a reader's question without an answer, not a promise. `panel fanout` shows the real searches.
This is coverage, not quality: it says where there is nothing, not whether what is there is good.

Config: "coverage": {topic: {"pages": ["/guides/x/"], "subquestions": {name: ["regex", ...]}}}.
A sub-question is covered if any regex matches the prose of any page of the topic.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from ..core import Context, Issue, advisory


def gaps(ctx: Context) -> Tuple[List[str], List[Tuple[str, str]]]:
    """(errors, gaps): errors are pages named in the config that do not exist; gaps are (topic, sub-question)."""
    errors, holes = [], []
    pages = ctx.site.indexable
    for topic, spec in ctx.config["coverage"].items():
        if topic.startswith("_"):
            continue
        errors += [f"{topic}: page {u} does not exist" for u in spec["pages"] if u not in pages]
        text = " ".join(pages[u].data.prose_text.lower() for u in spec["pages"] if u in pages)
        for name, patterns in spec["subquestions"].items():
            if not any(re.search(p, text, re.I) for p in patterns):
                holes.append((topic, name))
    return errors, holes


def subquestion_coverage(ctx: Context) -> List[Issue]:
    errors, holes = gaps(ctx)
    by_topic = {}
    for topic, name in holes:
        by_topic.setdefault(topic, []).append(name)
    issues = [Issue(e) for e in errors]
    issues += [advisory(f"{t}: nothing answers {', '.join(names)}") for t, names in by_topic.items()]
    return issues
