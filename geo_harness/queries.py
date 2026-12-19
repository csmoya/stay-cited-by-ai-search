"""Search Console queries that already rank near page one, the guide that should answer each, and whether its
title passes T1.

Rewriting a title only helps a query that is already close: at position 15 or better. Further down a new title
changes nothing (it takes time and links), so those are listed apart, with no suggestion. A Search Console export
does not say which page ranks for each query, so queries are matched to `target_queries` in geo.json; the rest are
paired with the guide whose title shares most words. That pairing is a suggestion: check it, then add the query to
`target_queries`.
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from .checks.titles import clean_title, content_words, judge_title
from .core import Context

NEAR = 15
_QUERY = ("top queries", "query", "queries", "consultas principales", "consulta", "consultas")


def read_queries(path) -> List[dict]:
    """Rows of query, clicks, impressions, position from the Queries CSV or the zip Search Console exports."""
    path = Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().startswith(("queries", "consultas"))), None)
            if name is None:
                raise ValueError(f"{path} has no Queries.csv")
            text = z.read(name).decode("utf-8-sig")
    else:
        text = path.read_text(encoding="utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    head = [h.strip().lower() for h in next(reader, [])]
    try:
        q = next(i for i, h in enumerate(head) if h in _QUERY)
        cl = next(i for i, h in enumerate(head) if h in ("clicks", "clics"))
        im = next(i for i, h in enumerate(head) if h in ("impressions", "impresiones"))
        po = next(i for i, h in enumerate(head) if h in ("position", "posición", "posicion"))
    except StopIteration:
        raise ValueError(f"{path}: expected query, clicks, impressions and position columns, got {head}") from None
    out = []
    for row in reader:
        if len(row) <= max(q, cl, im, po) or not row[q].strip():
            continue
        out.append({"query": " ".join(row[q].split()), "clicks": int(row[cl]), "impressions": int(row[im]),
                    "position": float(row[po].replace(",", "."))})
    return out


def _guide_for(query: str, targets: Dict[str, str], titles: Dict[str, str], also: Dict[str, list]) -> tuple:
    words = set(content_words(query))
    for url, target in targets.items():
        if any(t and set(content_words(t)) <= words for t in [target, *also.get(url, [])]):
            return url, "target"
    best, shared = None, 0
    for url, title in titles.items():
        n = len(words & set(content_words(title)))
        if n > shared:
            best, shared = url, n
    if best and shared >= 2 and shared >= len(words) / 2:
        return best, "suggested"
    return None, ""


def review(ctx: Context, rows: List[dict], near: int = NEAR) -> dict:
    suffix, targets = ctx.config["title_suffix"], ctx.config["target_queries"]
    max_length = ctx.params("T1")["max_length"]
    titles = {u: clean_title(p.data.title, suffix) for u, p in ctx.site.indexable.items() if ctx.config.is_guide(u)}
    close = []
    for r in sorted((r for r in rows if r["position"] <= near), key=lambda r: r["position"]):
        url, how = _guide_for(r["query"], targets, titles, ctx.config.also_queries)
        item = {**r, "guide": url, "match": how}
        if url and url in titles:
            item["title"] = titles[url]
            item["title_problems"] = judge_title(titles[url], targets.get(url) or r["query"], max_length)
        close.append(item)
    far = sorted((r for r in rows if r["position"] > near), key=lambda r: -r["impressions"])
    return {"near": near, "close": close, "far": far}


def format_review(data: dict, top: Optional[int] = 10) -> str:
    lines = [f"Queries at position {data['near']} or better: {len(data['close'])}", ""]
    for r in data["close"]:
        ctr = f"{100 * r['clicks'] / r['impressions']:.0f}%" if r["impressions"] else "-"
        lines.append(f"- '{r['query']}'  pos {r['position']:.1f} · {r['impressions']} impressions · CTR {ctr}")
        if not r["guide"]:
            lines.append("    no guide: a new guide, or a brand or navigational query")
        elif "title" not in r:
            lines.append(f"    {r['match']}: {r['guide']} (not in the build)")
        else:
            verdict = "passes T1" if not r["title_problems"] else "; ".join(r["title_problems"])
            lines.append(f"    {r['match']}: {r['guide']}  '{r['title']}'  {verdict}")
    far = data["far"]
    lines += ["", f"Below position {data['near']} ({len(far)} queries, {sum(r['impressions'] for r in far)} "
                  "impressions): a title will not move them."]
    lines += [f"  {r['impressions']:>5} · pos {r['position']:.0f} · {r['query']}" for r in far[:top]]
    return "\n".join(lines)
