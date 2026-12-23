"""Sites that link to your competitors and not to you, from link exports (Bing Webmaster Tools gives them for any site).

Third-party guides disagree about the columns of Bing's export, so the reader accepts the names they give and says
which columns it found when none fits. Every tool sees a part of the links: a site missing here may still link.
"""
from __future__ import annotations

import csv
import io
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List

from .panel import cited_sources, domain, is_own

_LINKING = ("source url", "source page", "referring page", "referring page url", "source domain", "referring domain",
            "linking domain", "linking site", "domain", "domains", "url")


def linking_domains(path) -> Dict[str, str]:
    """{linking domain: one page of it that links} from a CSV or TSV export."""
    raw = Path(path).read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    first = text.split("\n", 1)[0]
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=max(",;\t", key=first.count))
    head = [h.strip().lower().replace("_", " ") for h in next(rows, [])]
    column = next((head.index(name) for name in _LINKING if name in head), None)
    if column is None:
        raise ValueError(f"{path}: no column with the linking page or domain, got {head}")
    out: Dict[str, str] = {}
    for row in rows:
        value = row[column].strip() if len(row) > column else ""
        d = domain(value) if value else ""
        if "." in d:
            out.setdefault(d, value)
    if not out:
        raise ValueError(f"{path}: no linking domains")
    return out


def gap(rivals: Dict[str, Dict[str, str]], mine: Iterable[str], own: Iterable[str], answers: List[dict] = ()) -> List[dict]:
    """Domains that link to a rival and not to you: first the ones AI answers cite, then the ones most rivals share."""
    mine, own, cited = set(mine), set(own), dict(cited_sources(list(answers)))
    who: Dict[str, List[str]] = {}
    for name, found in rivals.items():
        for d in found:
            if d not in mine and not is_own(d, own):
                who.setdefault(d, []).append(name)
    out = [{"domain": d, "rivals": names, "cited_in": cited.get(d, 0), "example": rivals[names[0]][d]}
           for d, names in who.items()]
    return sorted(out, key=lambda x: (-x["cited_in"], -len(x["rivals"]), x["domain"]))


def format_gap(rows: List[dict], counts: Counter, top: int) -> str:
    lines = ["Linking domains in each export (a partial sample, never the total):"]
    lines += [f"  {n:>5}  {name}" for name, n in counts.items()]
    lines.append("\nThey link to a competitor and not to you (answers that cite them · competitors · site):")
    lines += [f"  {r['cited_in']:>3}  {len(r['rivals']):>2}  {r['example']}" for r in rows[:top]]
    if len(rows) > top:
        lines.append(f"  and {len(rows) - top} more: --top or --format json")
    lines.append("\nOpen each one: ask only where your product belongs, and never pay for a link that passes ranking.")
    return "\n".join(lines)
