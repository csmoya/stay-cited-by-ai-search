"""A short weekly plan out of what the other commands already know, and whether the last plans worked.

`check`, `panel` and `queries` each print their own list. This joins them into a few moves a person can approve, each
one with its evidence and the questions it is meant to win. It proposes: it never edits a page or contacts anyone.

How moves are chosen:
  - From the latest answers of each question, engine and variant. An old loss that is already won proposes nothing.
  - The best move of each kind comes before the second of any kind, so ten broken pages cannot hide the listing that
    half the answers read. Within a kind, moves that touch more questions go first.
  - A page frozen by `refresh`, a move already approved and a move still being measured are held, with the reason.

How a done move is judged: its questions before and after, on the same engines and variants, next to the questions
no move was aimed at. Those are the control group: if they rose too, the engines changed, not your page.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from . import panel
from .rules import Result

KINDS = ("site", "brand", "page", "elsewhere", "title")
WHERE = {"site": "your site", "brand": "your site", "page": "your site", "title": "your site", "elsewhere": "elsewhere"}
# Pages of others where a brand can earn a place. A competitor's product or pricing page is not one of them.
ELSEWHERE = {
    "directory": "Get listed, with a complete entry, in the directories these answers read",
    "review-site": "Get listed and reviewed on the review sites these answers read",
    "listicle": "Ask to be included in the lists these answers read, or publish your own",
    "comparison": "Ask to be included in the comparisons these answers read, or publish your own",
    "forum": "Answer in the threads these answers read, saying who you are",
    "article": "Offer the authors of the articles these answers read something to add",
    "video": "Offer the authors of the videos these answers read a demo",
    "reference": "Correct or complete, with sources, the reference pages these answers read",
    "code": "Be useful in the code repositories these answers read",
}
PAGE_MOVES = {
    "open": "Publish the clearest answer to the question",
    "cited-not-picked": "Make the case on the page: who it is for, price, comparison, proof",
    "named-not-picked": "Answer the objection that made the answer pick another product",
}
Key = Tuple[bool, str]  # (is it a brand question, prompt id)


def _key(r: dict) -> Key:
    return panel.is_brand(r), panel.question(r)


def _series(r: dict) -> tuple:
    return _key(r), r["engine"], r["variant"]


def latest(rows: Iterable[dict]) -> List[dict]:
    """The rows of the last date of each question, engine and variant (engines are not all asked on one day)."""
    rows = list(rows)
    last: Dict[tuple, str] = {}
    for r in rows:
        last[_series(r)] = max(last.get(_series(r), ""), r["date"])
    return [r for r in rows if r["date"] == last[_series(r)]]


def _reason(r: dict) -> Optional[str]:
    """Why an answer was lost. Without a label, what the row itself says: cited, or absent."""
    if not panel.is_lost(r):
        return None
    return r.get("lost_reason") or ("cited-not-picked" if r.get("cites") == "1" else "absent")


def _move(kind: str, target: str, do: str, evidence: str, rows=(), pages=(), queries=()) -> dict:
    questions = {_key(r): r.get("prompt", "") for r in rows}
    return {"id": f"{kind}:{target}", "kind": kind, "where": WHERE[kind], "do": do, "evidence": evidence,
            "pages": list(pages), "queries": list(queries),
            "questions": [{"id": pid, "brand": brand, "prompt": text} for (brand, pid), text in sorted(questions.items())],
            "approved": False, "done": None, "_weight": (len(questions), len(rows))}


# --- candidates: one function per kind ------------------------------------------------------------
def site_moves(results: List[Result], frozen: Iterable[str]) -> List[dict]:
    blocking = [r for r in results if r.blocking]
    if not blocking:
        return []
    text = " ".join(i.message for r in blocking for i in r.issues)
    touched = [u for u in frozen if u in text]
    care = f". Frozen by an experiment, change only what blocks: {', '.join(touched)}" if touched else ""
    return [_move("site", "check", "Fix what blocks the next publish (run `check` for the pages)" + care,
                  "; ".join(f"{r.rule.id} {r.rule.title}" for r in blocking))]


def brand_moves(rows: List[dict], brand: str, own: Iterable[str], site_path) -> List[dict]:
    moves = []
    asked = [r for r in rows if panel.is_brand(r)]
    lost = [r for r in asked if r.get("mentions") == "0" or r.get("lost_reason") == "absent"
            or r.get("accuracy") in ("confused", "invented")]
    if lost:
        moves.append(_move("brand", "identity", f"Make a search for {brand or 'the brand'} by name find you: the name "
                           "in the home title, one line saying what it is, the same name on every profile",
                           f"{len(lost)} of {len(asked)} answers to brand questions did not find it or took it for another", lost))
    for c in panel.wrong_claims(rows):
        source = next((s for s, _ in c["sources"] if s), None)
        theirs = source and not panel.is_own(source, own)
        do = "Get it corrected at its source" if theirs else "State the right fact plainly on your site"
        m = _move("brand", c["claim"], f"{do}. The answer says: \"{c['claim']}\"", f"{c['answers']} answer(s) say it",
                  [r for r in rows if (r.get("wrong_claim") or "").strip() == c["claim"]],
                  pages=[(not theirs and site_path(source)) or source] if source else [])
        m["where"] = "elsewhere" if theirs else "your site"
        moves.append(m)
    return moves


def page_moves(rows: List[dict], cfg: dict, own: Iterable[str], site_path) -> List[dict]:
    """One move per reason and page of yours: the expected page of the question, else the one the answers cite."""
    expected = {str(p["id"]): site_path(p["expected_page"]) for p in cfg["prompts"] if p.get("expected_page")}
    groups: Dict[tuple, List[dict]] = {}
    for r in rows:
        reason = _reason(r)
        if panel.is_brand(r) or reason not in PAGE_MOVES:
            continue
        cited = [site_path(u) or u for u in sorted(panel.source_urls(r)) if panel.is_own(u, own)]
        page = expected.get(panel.question(r)) or (cited[0] if cited else None)
        groups.setdefault((reason, page or panel.question(r), page), []).append(r)
    moves = []
    for (reason, target, page), rs in groups.items():
        cited = Counter(site_path(u) or u for r in rs for u in sorted(panel.source_urls(r)) if panel.is_own(u, own))
        other = [u for u, _ in cited.most_common() if u != page]
        evidence = f"{len(rs)} answer(s): {reason}" + (f"; they cite {', '.join(other[:2])} instead" if page and other else "")
        moves.append(_move("page", f"{reason}:{target}", PAGE_MOVES[reason], evidence, rs, pages=[page] if page else []))
    return moves


def elsewhere_moves(rows: List[dict], own: Iterable[str]) -> List[dict]:
    """One move per type of third-party page read by answers that neither name nor cite the brand."""
    absent = [r for r in rows if not panel.is_brand(r) and _reason(r) == "absent"]
    moves = []
    for kind, do in ELSEWHERE.items():
        pages: Dict[str, set] = {}
        hit = []
        for r in absent:
            urls = {u for u in panel.source_urls(r) if not panel.is_own(u, own) and panel.page_type(u) == kind}
            if urls:
                hit.append(r)
            for u in urls:
                pages.setdefault(u, set()).add(_key(r))
        if hit:
            ranked = sorted(pages, key=lambda u: (-len(pages[u]), u))
            moves.append(_move("elsewhere", kind, do, f"{len(hit)} of {len(absent)} answers "
                               f"without the brand read one ({len(pages)} page(s), the most repeated first)", hit, ranked[:3]))
    return moves


def title_moves(review: Optional[dict], min_impressions: int) -> List[dict]:
    pages: Dict[str, List[dict]] = {}
    for q in (review or {}).get("close", []):
        if q.get("title_problems") and q["impressions"] >= min_impressions:
            pages.setdefault(q["guide"], []).append(q)
    moves = []
    for page, qs in pages.items():
        guess = "" if any(q["match"] == "target" for q in qs) else " (page matched by its title: confirm it)"
        m = _move("title", page, "Rewrite the title: " + "; ".join(qs[0]["title_problems"]) + guess,
                  ", ".join(f"'{q['query']}' at position {q['position']:.1f}, {q['impressions']} impressions" for q in qs[:3]),
                  pages=[page], queries=[{k: q[k] for k in ("query", "position", "impressions")} for q in qs])
        m["_weight"] = (sum(q["impressions"] for q in qs), 0)
        moves.append(m)
    return moves


# --- past plans -----------------------------------------------------------------------------------
def read_plan(path, today: dt.date) -> List[dict]:
    """The moves of a saved plan, with what the person wrote in `approved` and `done`."""
    try:
        moves = json.loads(Path(path).read_text(encoding="utf-8"))["moves"]
        for m in moves:
            m["id"], m["kind"], m["pages"], [(q["id"], q["brand"]) for q in m["questions"]]
            [(q["query"], q["position"]) for q in m["queries"]]
            if not isinstance(m["approved"], bool):
                raise ValueError(f"{m['id']}: approved must be true or false")
            if m["done"] is None:
                continue
            if not m["approved"]:
                raise ValueError(f"{m['id']} is done but nobody approved it")
            if dt.date.fromisoformat(m["done"]) > today:
                raise ValueError(f"{m['id']} is done on {m['done']}, a future date")
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"{path} is not a usable plan: {e}") from e
    return moves


def _held(m: dict, past: List[dict], frozen: Dict[str, str], today: dt.date) -> Optional[str]:
    for u in m["pages"]:
        if u in frozen:
            return f"{u} is frozen: {frozen[u]}"
    if m["kind"] == "site":
        return None  # a publish that is blocked today is blocked, whatever was fixed before
    mine = {u for u in m["pages"] if u.startswith("/")}
    for p in past:
        # A second change to the same page of yours would blur the first one, whatever its reason.
        if not p["approved"] or (p["id"] != m["id"] and not mine & set(p["pages"])):
            continue
        if p["done"] is None:
            return f"{p['id']} is approved and not done yet"
        day = (today - dt.date.fromisoformat(p["done"])).days
        if day < panel.MIN_DAYS:
            return f"{p['id']} was done on {p['done']}: wait until day {panel.MIN_DAYS} to judge it (today is day {day})"
    return None


def _won(r: dict) -> Optional[bool]:
    """Did the answer go well? Brand questions: the facts are right. The rest: the brand is not lost."""
    if r.get("wrong_claim"):
        return False
    if panel.is_brand(r):
        if r.get("accuracy"):
            return r["accuracy"] == "correct"
        return False if r.get("mentions") == "0" else None
    return False if panel.is_lost(r) else (True if r.get("mentions") == "1" else None)


def _compare(rows: List[dict], done: str, wanted) -> dict:
    """Wins before and after `done` for the questions `wanted` accepts, on the series observed in both periods."""
    seen = [r for r in rows if wanted(_key(r)) and _won(r) is not None]
    before, after = latest(r for r in seen if r["date"] <= done), latest(r for r in seen if r["date"] > done)
    both = {_series(r) for r in before} & {_series(r) for r in after}
    before, after = ([r for r in rs if _series(r) in both] for rs in (before, after))
    b, a = ((sum(map(_won, rs)), len(rs)) for rs in (before, after))
    change = None
    if both:
        (b_low, b_high), (a_low, a_high) = panel.wilson(*b), panel.wilson(*a)
        change = "up" if a_low > b_high else "down" if a_high < b_low else "no clear change"
    return {"before": b, "after": a, "change": change, "last": max((r["date"] for r in after), default=None),
            # Rows filled by `panel collect` have no label until someone reads them, and would count as won.
            "unread": any(r.get("lost_reason") for r in before) and sum(map(_won, after)) > 0
                      and not any(r.get("lost_reason") for r in after)}


def follow_up(past: List[dict], rows: List[dict], queries: Iterable[dict] = ()) -> List[dict]:
    """What happened with each approved move of the saved plans."""
    done = [m for m in past if m["done"]]
    aimed = {(q["brand"], str(q["id"])) for m in done for q in m["questions"]}
    now = {q["query"]: q for q in queries}
    out = []
    for m in past:
        if not m["approved"]:
            continue
        item = {"id": m["id"], "done": m["done"], "verdict": "approved, not done"}
        if m["done"] and m["queries"]:
            item["queries"] = [{"query": q["query"], "before": q["position"], "after": now.get(q["query"], {}).get("position")}
                               for q in m["queries"]]
            item["verdict"] = "positions move on their own too: use `refresh measure` for a control group"
        elif m["done"] and not m["questions"]:
            item["verdict"] = "done: `check` says whether it still blocks"
        elif m["done"]:
            mine = {(q["brand"], str(q["id"])) for q in m["questions"]}
            own = _compare(rows, m["done"], lambda k: k in mine)
            rest = _compare(rows, m["done"], lambda k: k not in aimed and k[0] in {brand for brand, _ in mine})
            item.update(answers=own, untouched=rest)
            if not own["change"]:
                item["verdict"] = "no answers to compare: pass the panels from before and after it, same engines"
            else:
                day = (dt.date.fromisoformat(own["last"]) - dt.date.fromisoformat(m["done"])).days
                item["verdict"] = own["change"]
                if day < panel.MIN_DAYS:
                    item["verdict"] = f"too early (day {day} of {panel.MIN_DAYS})"
                elif own["change"] != "no clear change" and own["change"] == rest["change"]:
                    item["verdict"] += ", and so did the questions nobody worked on: probably the engines, not the move"
                elif own["change"] != "no clear change" and not rest["change"]:
                    item["verdict"] += ", with no untouched questions to compare against"
                shared = [o["id"] for o in done if o is not m and mine & {(q["brand"], str(q["id"])) for q in o["questions"]}]
                if shared:
                    item["verdict"] += f"; {', '.join(shared)} aimed at the same questions: the change belongs to all of them"
                if own["unread"]:
                    item["verdict"] += "; no lost_reason after the move: read those answers before believing it"
        out.append(item)
    return out


# --- the plan -------------------------------------------------------------------------------------
def build(results, rows, cfg, own, site_path, brand="", review=None, queries=(), past=(), frozen=None, today=None,
          top=5, min_impressions=30) -> dict:
    today, frozen, past = today or dt.date.today(), frozen or {}, list(past)
    now = latest(rows)
    by_kind = {"site": site_moves(results, frozen), "brand": brand_moves(now, brand, own, site_path),
               "page": page_moves(now, cfg, own, site_path), "elsewhere": elsewhere_moves(now, own),
               "title": title_moves(review, min_impressions)}
    ranked, held = [], []
    for order, kind in enumerate(KINDS):
        place = 0
        for m in sorted(by_kind[kind], key=lambda m: tuple(-n for n in m["_weight"])):
            del m["_weight"]
            why = _held(m, past, frozen, today)
            if why:
                held.append({"id": m["id"], "why": why})
            else:
                ranked.append((place, order, m))
                place += 1
    moves = [m for _, _, m in sorted(ranked, key=lambda x: x[:2])]
    absent = [r for r in now if not panel.is_brand(r) and _reason(r) == "absent"]
    return {"date": today.isoformat(),
            "based_on": {"answers": len(now), "questions": len({_key(r) for r in now}),
                         "engines": sorted({r["engine"] for r in now}), "dates": sorted({r["date"] for r in now}),
                         "from_memory": sum(not panel.source_urls(r) for r in absent)},
            "moves": moves[:top], "left_out": len(moves[top:]), "held": held, "past": follow_up(past, rows, queries)}


def _score(pair) -> str:
    return f"{pair[0]}/{pair[1]}"


def format_plan(data: dict) -> str:
    b = data["based_on"]
    lines = [f"Plan for {data['date']}"]
    if b["answers"]:
        lines.append(f"Based on {b['answers']} answers to {b['questions']} questions · {', '.join(b['engines'])} · "
                     f"{b['dates'][0]}" + (f" to {b['dates'][-1]}" if len(b["dates"]) > 1 else ""))
    else:
        lines.append("No AI answers given: this plan only knows the site and the search queries.")
    if data["past"]:
        lines.append("\nWhat happened with earlier moves:")
    for p in data["past"]:
        lines.append(f"  {p['id']}" + (f" (done {p['done']})" if p["done"] else "") + f": {p['verdict']}")
        if p.get("answers", {}).get("change"):
            a, u = p["answers"], p["untouched"]
            lines.append(f"      won {_score(a['before'])} -> {_score(a['after'])}"
                         + (f" · untouched questions {_score(u['before'])} -> {_score(u['after'])}" if u["change"] else ""))
        for q in p.get("queries", []):
            after = f"{q['after']:.1f}" if q["after"] is not None else "not in this export"
            lines.append(f"      '{q['query']}' position {q['before']:.1f} -> {after}")
    number = 0
    for where in ("your site", "elsewhere"):
        moves = [m for m in data["moves"] if m["where"] == where]
        if moves:
            lines.append("\nOn your site:" if where == "your site" else "\nElsewhere (it depends on other people):")
        for m in moves:
            number += 1
            lines.append(f"  {number}. {m['do']}")
            lines += [f"       {u}" for u in m["pages"]]
            lines.append(f"     why: {m['evidence']}")
            if m["questions"]:
                lines.append(f"     to win: {len(m['questions'])} question(s), e.g. {m['questions'][0]['prompt'] or m['questions'][0]['id']}")
    if not data["moves"]:
        lines.append("\nNothing to propose.")
    if data["left_out"]:
        lines.append(f"\n{data['left_out']} more move(s) left out: finish these first, or raise --top.")
    if data["held"]:
        lines.append("\nNot now:")
        lines += [f"  {h['id']}: {h['why']}" for h in data["held"]]
    if b["from_memory"]:
        lines.append(f"\n{b['from_memory']} answer(s) without the brand cited nothing: answered from memory, slow to move.")
    if data["moves"]:
        lines.append("\nNothing here is done or approved. Save it with --save, set \"approved\": true on the moves you want, "
                     f"and \"done\": \"YYYY-MM-DD\" when each is live. Ask the same questions again from day {panel.MIN_DAYS}.")
    return "\n".join(lines)
