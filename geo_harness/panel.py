"""AI answer panel: prompts x engines x repetitions, summarized with honest uncertainty.

The panel is filled by hand or by an agent, one CSV row per answer. Columns:
  date, engine, prompt_id, variant, repetition, market, words, prompt, mentions, cites, brands, sources,
  accuracy, lost_reason, wrong_claim, claim_source, notes
  mentions / cites: 1 or 0 (the answer names the brand / links the site)
  brands, sources: separated by ';'
  market: where the buyer asks from (us-en, ar-es...); words: category | buyer (how the prompt is worded)
  accuracy (brand prompts only): correct | confused | invented
  lost_reason (answers that do not pick the brand): open | absent | cited-not-picked | named-not-picked | misdescribed
  wrong_claim / claim_source: what an answer gets wrong about the brand, and the URL it took it from

Why it is built this way:
  - Answers vary run to run. Each rate comes with a 95% Wilson interval, and no change is judged before the
    series spans `MIN_DAYS` days.
  - Cited sources matter more than competing brands: the domains an engine already reads in your category are
    your list of places to earn a mention.
  - A small buyer hint ("I am a lawyer...") changes most of an answer, so personas are a first-class variant.
"""
from __future__ import annotations

import csv
import datetime
import itertools
import math
import re
import statistics
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from .urls import site_path

COLUMNS = ["date", "engine", "prompt_id", "variant", "repetition", "market", "words", "prompt", "asked",
           "mentions", "cites", "searched", "queries", "retrieved", "brands", "sources", "accuracy", "lost_reason", "wrong_claim", "claim_source", "notes"]
WORDS = ("category", "buyer")
# Why an answer does not pick the brand, and the first move each reason calls for.
LOST_REASONS = {
    "open": "no product picked: publish the clearest answer to that exact question",
    "absent": "brand neither named nor cited: be on the pages the answer reads, or publish the type of page it reads",
    "cited-not-picked": "your page is read but does not make the case: who it is for, price, comparison, proof",
    "named-not-picked": "named, others picked: answer the objection the answer gives, on your page and at its source",
    "misdescribed": "a wrong fact about the brand is why: fix it at the source the answer cites",
}
# How far your site got in an answer that does not cite it, and where the work is.
STAGES = {
    "no-search": "answered from memory without searching: no page change will move it",
    "not-retrieved": "searched and your site was not in the results: indexing, title and focus, or the sites it did find",
    "not-cited": "your page was in the results and was not cited: the paragraph that answers that question",
}
MIN_DAYS = 30
MIN_ASKED = 8  # runs of one question before a share of answers says much (arXiv 2604.07585: 7 for brands, 8 for sources)


def wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """95% Wilson score interval for k successes out of n. With n = 0 nothing is known: (0, 1)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - margin), min(1.0, centre + margin)


def split_list(value: Optional[str]) -> List[str]:
    return [x.strip().lower() for x in (value or "").split(";") if x.strip()]


def source_urls(r: dict) -> set:
    """The URLs an answer cites, as written: split_list lowercases, and a path or a video id does not survive that."""
    return {u.strip() for u in (r.get("sources") or "").split(";") if u.strip()}


def search_queries(r: dict) -> List[str]:
    """The searches the engine made for an answer, as it wrote them."""
    return [q.strip() for q in (r.get("queries") or "").split(";") if q.strip()]


def domain(url: str) -> str:
    """Host of a URL or bare domain, lower case, without www., port, fragment or credentials."""
    u = url.strip().lower()
    try:
        host = urlsplit(u if "://" in u else "//" + u).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def mode(r: dict) -> str:
    """How the question was put: "plain", or "sources" when it also asked for the pages used. Asking for sources makes
    an engine search far more often, so the two are never averaged. Blank is how `collect` asked before it said so."""
    return "plain" if r.get("asked") == "plain" else "sources"


def compare(before: Tuple[int, int], after: Tuple[int, int]) -> str:
    """up, down or no clear change between two (successes, answers): the intervals have to be apart."""
    (b_low, b_high), (a_low, a_high) = wilson(*before), wilson(*after)
    return "up" if a_low > b_high else "down" if a_high < b_low else "no clear change"


def template(cfg: dict, engines: List[str], repetitions: int, variants: List[str],
             today: Optional[datetime.date] = None, asked: Iterable[str] = ("",)) -> List[dict]:
    """Empty panel rows to fill: every prompt of every variant on every engine, `repetitions` times per way of asking."""
    asked = list(asked)
    if not set(asked) <= {"", "sources", "plain"}:
        raise ValueError("asked must be sources, plain or both")
    day = (today or datetime.date.today()).isoformat()
    # market and words travel from geo.json to every row of the prompt.
    meta = {(family, str(p["id"])): {k: p[k] for k in ("market", "words") if p.get(k)}
            for family in ("prompts", "brand_prompts") for p in cfg[family]}
    rows = []
    for variant in variants:
        for pid, text in _prompts(cfg, variant):
            for engine, how in itertools.product(engines, asked):
                for r in range(1, repetitions + 1):
                    row = {c: "" for c in COLUMNS}
                    row.update(date=day, engine=engine, prompt_id=str(pid), variant=variant,
                               repetition=str(r), prompt=text, asked=how,
                               **meta.get(("brand_prompts" if variant == "brand" else "prompts", str(pid)), {}))
                    rows.append(row)
    return rows


def _prompts(cfg: dict, variant: str) -> List[Tuple[str, str]]:
    if variant == "brand":
        return [(p["id"], p["prompt"]) for p in cfg["brand_prompts"]]
    base = [(p["id"], p["prompt"]) for p in cfg["prompts"]]
    if variant == "base":
        return base
    if variant not in cfg["personas"]:
        raise ValueError(f"unknown variant '{variant}': use base, brand or a persona from panel.personas")
    prefix = cfg["personas"][variant]
    return [(pid, prefix + text) for pid, text in base]


def check_labels(line: int, r: dict) -> None:
    """A label that contradicts the row is an error to fix, not a number to average."""
    words, reason = r.get("words", ""), r.get("lost_reason", "")
    if words not in ("",) + WORDS:
        raise ValueError(f"row {line}: words must be {' or '.join(WORDS)} or blank")
    if r.get("asked", "") not in ("", "sources", "plain"):
        raise ValueError(f"row {line}: asked must be sources, plain or blank")
    if r.get("searched", "") not in ("", "0", "1"):
        raise ValueError(f"row {line}: searched must be 0, 1 or blank")
    if r.get("searched") == "0" and (r.get("queries") or r.get("retrieved")):
        raise ValueError(f"row {line}: searched 0 contradicts queries or retrieved")
    if reason and reason not in LOST_REASONS:
        raise ValueError(f"row {line}: lost_reason must be one of {', '.join(LOST_REASONS)}")
    contradiction = {
        "absent": r.get("mentions") == "1" or r.get("cites") == "1",
        "cited-not-picked": r.get("cites") == "0",
        "named-not-picked": r.get("mentions") == "0",
        "misdescribed": not r.get("wrong_claim"),
    }.get(reason)
    if contradiction:
        raise ValueError(f"row {line}: lost_reason {reason} contradicts mentions, cites or wrong_claim")
    if r.get("claim_source") and not r.get("wrong_claim"):
        raise ValueError(f"row {line}: claim_source needs the wrong_claim it is the source of")


def answered(rows: Iterable[dict]) -> List[dict]:
    complete = []
    for line, r in enumerate(rows, 2):
        for field in ("mentions", "cites"):
            if r.get(field, "") not in ("", "0", "1"):
                raise ValueError(f"row {line}: {field} must be 0, 1 or blank")
        check_labels(line, r)
        if r.get("mentions") or r.get("cites"):
            if not all(r.get(k) for k in ("date", "engine", "variant")):
                raise ValueError(f"row {line}: missing date, engine or variant")
            datetime.date.fromisoformat(r["date"])
            complete.append(r)
    return complete


def summary(rows: List[dict], by_date=False) -> List[dict]:
    """Per (engine, variant): n, mention and citation rates with intervals, top brands and sources, accuracy."""
    groups = {}
    for r in rows:
        groups.setdefault((r["date"] if by_date else "", r["engine"], r["variant"], mode(r)), []).append(r)
    out = []
    for (day, engine, variant, asked), rs in sorted(groups.items()):
        n = len(rs)
        nm = sum(r.get("mentions") in ("0", "1") for r in rs)
        nc = sum(r.get("cites") in ("0", "1") for r in rs)
        mentions = sum(r.get("mentions") == "1" for r in rs)
        cites = sum(r.get("cites") == "1" for r in rs)
        out.append({
            "engine": engine, "variant": variant, "asked": asked, "n": n, "mentions": mentions, "cites": cites,
            "date": day, "n_mentions": nm, "n_cites": nc,
            "ci_mentions": wilson(mentions, nm), "ci_cites": wilson(cites, nc),
            "n_searched": sum(r.get("searched") in ("0", "1") for r in rs),
            "searched": sum(r.get("searched") == "1" for r in rs),
            "brands": Counter(b for r in rs for b in split_list(r.get("brands"))).most_common(8),
            "accuracy": dict(Counter(r["accuracy"] for r in rs if r.get("accuracy"))),
            # Distinct questions, not answers: three repetitions of one cited prompt are one cited question.
            "questions": len({question(r) for r in rs if r.get("cites") in ("0", "1")} - {""}),
            "cited_questions": len({question(r) for r in rs if r.get("cites") == "1"} - {""}),
        })
    return out


def question(r: dict) -> str:
    """Which question a row answers: its prompt_id, else its prompt text, else unknown ("")."""
    return (r.get("prompt_id") or r.get("prompt") or "").strip()


def is_brand(r: dict) -> bool:
    """A question that names the brand (variant brand, marca, marca-es...), not one a buyer would ask."""
    return r.get("variant", "").split("-")[0] in ("brand", "marca")


def is_lost(r: dict) -> bool:
    """The answer does not pick the brand: it has a lost_reason or, when none was recorded, names it nowhere."""
    return bool(r.get("lost_reason")) or r.get("mentions") == "0"


def unique_observations(rows: List[dict], warn=None) -> List[dict]:
    """One row per (date, engine, prompt_id, variant, repetition, mode). An identical repeat (a CSV imported twice) is
    dropped with a warning; two different answers under one identity are an error."""
    seen = {}
    unique = []
    for line, row in enumerate(rows, start=2):
        key = tuple((row.get(f) or "").strip() for f in ("date", "engine", "prompt_id", "variant", "repetition")) + (mode(row),)
        if not all(key):
            unique.append(row)  # answered() reports what is missing
            continue
        if key in seen:
            first, previous = seen[key]
            if previous != row:
                raise ValueError(f"conflicting observations in rows {first} and {line}: {key}")
            if warn:
                warn(f"duplicate observation, rows {first} and {line}")
            continue
        seen[key] = (line, row)
        unique.append(row)
    return unique


def lost_reasons(rows: List[dict]) -> List[Tuple[str, int]]:
    """Answers per lost_reason, most common first."""
    return Counter(r["lost_reason"] for r in rows if r.get("lost_reason")).most_common()


def by_words(rows: List[dict]) -> List[dict]:
    """Mention and citation rates for prompts in category words against prompts in buyer words. A brand that wins
    "best note app" and vanishes from "my notes are a mess across three laptops" has a words gap."""
    out = []
    for w in WORDS:
        rs = [r for r in rows if r.get("words") == w]
        if not rs:
            continue
        nm = sum(r.get("mentions") in ("0", "1") for r in rs)
        nc = sum(r.get("cites") in ("0", "1") for r in rs)
        m = sum(r.get("mentions") == "1" for r in rs)
        c = sum(r.get("cites") == "1" for r in rs)
        out.append({"words": w, "n": len(rs), "mentions": m, "n_mentions": nm, "ci_mentions": wilson(m, nm),
                    "cites": c, "n_cites": nc, "ci_cites": wilson(c, nc)})
    return out


def wrong_claims(rows: List[dict]) -> List[dict]:
    """Each wrong claim with the sources answers took it from. A claim with a source is fixed at that source; a
    claim without one usually means your own site does not state the fact plainly."""
    claims: Dict[str, Counter] = {}
    for r in rows:
        claim = (r.get("wrong_claim") or "").strip()
        if claim:
            claims.setdefault(claim, Counter())[(r.get("claim_source") or "").strip()] += 1
    out = [{"claim": k, "answers": sum(v.values()), "sources": [(s or None, n) for s, n in v.most_common()]}
           for k, v in claims.items()]
    return sorted(out, key=lambda x: (-x["answers"], x["claim"]))


def cited_sources(rows: List[dict], own_domains: Iterable[str] = ()) -> List[Tuple[str, int]]:
    """Domains cited across answers, counted once per answer, excluding your own."""
    own = {d.lower() for d in own_domains}
    c: Counter = Counter()
    for r in rows:
        for d in {domain(s) for s in split_list(r.get("sources"))}:
            if d and d not in own:
                c[d] += 1
    return c.most_common()


# Sections whose paths are never a store, after an optional language prefix (/es/, /en-us/).
_EDITORIAL = re.compile(r"^/(?:[a-z]{2}(?:[-_][a-z]{2})?/)?(?:blog|docs|documentation|developers?|api|help|support|"
                        r"faq|guides?|learn|news|articles?|resources|academy|ayuda|soporte|guias?|noticias|articulos?|"
                        r"recursos)(?:/|$)")
_MARKETPLACES = ("amazon.", "ebay.", "walmart.", "etsy.", "target.", "bestbuy.", "aliexpress.", "mercadolibre.",
                 "mercadolivre.")


# Third-party pages a site cannot publish itself: they become tasks (be listed, answer the thread, fix the fact).
# Matched against whole words of the host (split on dots and hyphens): notes-review.example is a review site,
# preview.example.com is not.
_HOST_KINDS = (
    ("forum", {"reddit", "quora", "stackexchange", "stackoverflow", "ycombinator", "forum", "forums", "community",
               "discourse"}),
    ("video", {"youtube", "youtu", "vimeo", "tiktok", "video", "videos"}),
    ("reference", {"wikipedia", "wiki", "wikis"}),
    ("review-site", {"g2", "capterra", "trustpilot", "producthunt", "getapp", "review", "reviews"}),
    # Listings an answer reads to learn how to install or connect a tool: get listed, keep the entry accurate.
    ("directory", {"mcpservers", "glama", "smithery", "pulsemcp", "mcpmarket", "chromewebstore", "pypi", "npmjs",
                   "unpkg", "sourcepulse", "alternativeto", "saasworthy"}),
    ("code", {"github", "githubusercontent", "gitlab", "codeberg", "huggingface"}),
    ("paper", {"arxiv", "aclanthology", "openreview", "semanticscholar", "researchgate"}),
)
# Blogging platforms: whatever the path, a post.
_BLOG_HOSTS = {"dev", "hackernoon", "medium", "substack", "hashnode", "wordpress", "blogspot", "ghost"}


def page_type(url: str) -> str:
    """What kind of page a cited URL is, from its host and path: forum, video, reference, review-site, directory,
    code, paper, product, collection, comparison, listicle, pricing, article, home or page. A first pass to open
    and confirm."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return "page"
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.lower() or "/"
    words = set(re.split(r"[.-]", host))
    if host == "dev.to" or words & (_BLOG_HOSTS - {"dev"}):
        return "article"
    for kind, names in _HOST_KINDS:
        if words & names:
            return kind
    if path.endswith(".pdf"):
        return "paper"
    if re.search(r"/(?:directory|directories|directorio|servers|integrations|apps|marketplace)/[^/]+", path):
        return "directory"
    market = any(m in host for m in _MARKETPLACES)
    editorial = bool(_EDITORIAL.match(path)) or host.split(".")[0] in ("blog", "docs", "help", "support")
    if not editorial:
        if (re.search(r"/(?:products?|productos?|produtos?)/[^/]+", path)
                or re.search(r"/(?:dp|gp/product)/[a-z0-9]{10}(?:/|$)", path)
                or re.search(r"(?:^|/)ml[a-z]-?\d{6,}", path) or host.startswith("articulo.mercadoli")
                or (market and re.search(r"/(?:itm|ip|listing|p)/[^/]+", path))):
            return "product"
        if re.search(r"/(?:collections?|category|categories|categorias?|shop|tienda|catalog|catalogo)(?:/|$)|/c/[^/]+", path):
            return "collection"
    if re.search(r"(?:^|[/-])(?:vs|versus|compare|comparison|comparativa)(?:[/-]|$)", path):
        return "comparison"
    if re.search(r"(?:^|[/-])(?:best|top|alternatives?|alternativas?|mejores)(?:[/-]|$)", path):
        return "listicle"
    if re.search(r"/(?:pricing|precios|planes|plans)(?:/|$)", path):
        return "pricing"
    if re.search(r"/(?:19|20)\d\d/(?:0?[1-9]|1[0-2])(?:/|$)|/(?:news|noticias|actualidad)/", path):
        return "article"  # a dated or news URL is an article, wherever the site keeps it
    if editorial or host.split(".")[0] == "blog":
        return "article"
    return "home" if path == "/" else "page"


def cited_page_types(rows: List[dict]) -> List[Tuple[str, int]]:
    """Kinds of page the answers cite, each counted once per answer that cites one. Whether answers quote product
    pages or articles for a question decides which page to fix."""
    c: Counter = Counter()
    for r in rows:
        for kind in {page_type(s) for s in split_list(r.get("sources"))}:
            c[kind] += 1
    return c.most_common()


def series_days(rows: List[dict]) -> int:
    dates = sorted(r["date"] for r in rows if r.get("date"))
    if not dates:
        return 0
    return (datetime.date.fromisoformat(dates[-1]) - datetime.date.fromisoformat(dates[0])).days


def relevance(rows: List[dict], terms: List[str], enough: int = 3) -> List[Tuple[float, str, List[str]]]:
    """Topical relevance (0 to 1) of pages that link to you or mention you, by the category terms in their title
    and URL: `enough` terms already score 1. A link from an off-topic page carries less weight with AI search."""
    out = []
    for r in rows:
        text = f"{r.get('title', '')} {r.get('url', '')}".lower()
        hits = [t for t in terms if t.lower() in text]
        out.append((min(1.0, len(hits) / enough), r.get("url", ""), hits))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def authority_gap(rows: List[dict]) -> Optional[dict]:
    """Your authority score against the category leaders on the latest date.
    Rows: domain, score, date, role (own | leader), source. Use the same metric source every time."""
    if not rows:
        return None
    last = max(r["date"] for r in rows)
    today = [r for r in rows if r["date"] == last]
    own = [float(r["score"]) for r in today if r["role"] == "own"]
    leaders = sorted(float(r["score"]) for r in today if r["role"] == "leader")
    if not own or not leaders:
        return None
    mine = own[0]
    return {"date": last, "own": mine, "median_leaders": statistics.median(leaders), "min_leaders": leaders[0],
            "below": sum(x > mine for x in leaders), "leaders": len(leaders)}


def read_csv(path) -> List[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        aliases = {"fecha": "date", "motor": "engine", "variante": "variant", "repeticion": "repetition",
                   "menciona": "mentions", "cita": "cites", "marcas": "brands", "fuentes": "sources",
                   "exactitud": "accuracy", "notas": "notes", "mercado": "market", "palabras": "words",
                   "motivo": "lost_reason", "dato_erroneo": "wrong_claim", "fuente_del_dato": "claim_source",
                   "preguntado": "asked", "busco": "searched", "busquedas": "queries", "recuperadas": "retrieved"}
        if reader.fieldnames:
            reader.fieldnames = [aliases.get(k, k) for k in reader.fieldnames]
        if reader.fieldnames and len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("duplicate panel headers")
        rows = list(reader)
        if any(None in r or None in r.values() for r in rows):
            raise ValueError("wrong number of CSV columns")
        return rows


def changes(rows: List[dict]) -> List[dict]:
    """First date against last, per engine, variant and mode, on the questions both dates asked."""
    groups: Dict[tuple, List[dict]] = {}
    for r in rows:
        groups.setdefault((r["engine"], r["variant"], mode(r)), []).append(r)
    out = []
    for (engine, variant, asked), rs in sorted(groups.items()):
        first, last = min(r["date"] for r in rs), max(r["date"] for r in rs)
        ends = [[r for r in rs if r["date"] == d] for d in (first, last)]
        both = ({question(r) for r in ends[0]} & {question(r) for r in ends[1]}) - {""}
        if first == last or not both:
            continue
        item = {"engine": engine, "variant": variant, "asked": asked, "first": first, "last": last, "questions": len(both)}
        for field in ("mentions", "cites"):
            before, after = (([r[field] == "1" for r in end if question(r) in both and r.get(field) in ("0", "1")])
                             for end in ends)
            if before and after:
                b, a = (sum(before), len(before)), (sum(after), len(after))
                item[field] = {"before": b, "after": a, "change": compare(b, a)}
        out.append(item)
    return out


def format_summary(rows: List[dict], own_domains=()) -> str:
    modes = sorted({mode(r) for r in rows}, reverse=True)
    if len(modes) > 1:  # two experiments: one report each
        titles = {"sources": "Asked for the sources used:", "plain": "Asked as a person would, with nothing added:"}
        return "\n\n\n".join(titles[m] + "\n\n" + format_summary([r for r in rows if mode(r) == m], own_domains)
                             for m in modes)

    def rate(s, field):
        n = s["n_" + field]
        if not n:
            return f"{field} unobserved"
        lo, hi = s["ci_" + field]
        return f"{field} {s[field]}/{n} (95% CI {lo:.0%}-{hi:.0%})"

    lines = []
    for s in summary(rows, by_date=True):
        lines.append(f"{s['date']} {s['engine']:<12}{s['variant']:<10} n={s['n']:<3} "
                     f"{rate(s, 'mentions')}  {rate(s, 'cites')}")
        if s["accuracy"]:
            lines.append(f"    brand accuracy: {s['accuracy']}")
        if s["questions"]:
            lines.append(f"    questions with a citation: {s['cited_questions']} of {s['questions']}")
        if s["n_searched"]:
            lines.append(f"    searched the web: {s['searched']}/{s['n_searched']}")
    moved = changes(rows)
    if moved:
        lines.append("\nFirst date against last, same questions:")
    for c in moved:
        for field in ("mentions", "cites"):
            if field in c:
                (b, bn), (a, an) = c[field]["before"], c[field]["after"]
                lines.append(f"  {c['engine']:<12}{c['variant']:<10} {field} {b}/{bn} -> {a}/{an}: {c[field]['change']}"
                             f"  ({c['first']} to {c['last']})")
    words = by_words(rows)
    if words:
        lines.append("\nCategory words against buyer words:")
        for w in words:
            lines.append(f"  {w['words']:<9} n={w['n']:<3} {rate(w, 'mentions')}  {rate(w, 'cites')}")
    reasons = lost_reasons(rows)
    if reasons:
        lines.append("\nWhy answers do not pick the brand (answers · first move):")
        lines += [f"  {n:>3}  {k}: {LOST_REASONS[k]}" for k, n in reasons]
    claims = wrong_claims(rows)
    if claims:
        lines.append("\nWhat answers get wrong about the brand (answers · source):")
        for c in claims[:10]:
            where = ", ".join(f"{s} ({n})" if s else f"no source ({n})" for s, n in c["sources"])
            lines.append(f"  {c['answers']:>3}  {c['claim']} · {where}")
    lines.append("\nMost cited sources (answers citing them):")
    lines += [f"  {n:>3}  {d}" for d, n in cited_sources(rows, own_domains)[:15]]
    kinds = cited_page_types(rows)
    if kinds:
        lines.append("\nCited page types (answers citing one):")
        lines += [f"  {n:>3}  {k}" for k, n in kinds]
    asked = Counter((r["engine"], r["variant"], question(r)) for r in rows if question(r))
    if asked and min(asked.values()) < MIN_ASKED:
        n = min(asked.values())
        lines.append(f"\nSome questions were asked {n} time(s). Never appearing in {n} of {n} still fits appearing in up to "
                     f"{wilson(0, n)[1]:.0%} of the answers: ask each one {MIN_ASKED} times before calling it lost.")
    days = series_days(rows)
    if days < MIN_DAYS:
        lines.append(f"\nSeries spans {days} day(s): do not judge any change before day {MIN_DAYS}.")
    return "\n".join(lines)


def is_own(url: str, domains) -> bool:
    d = domain(url)
    return any(d == o or d.endswith("." + o) for o in domains)


def own_domains_of(cfg: dict, site_url: str) -> set:
    return {domain(d) for d in cfg["own_domains"]} | {domain(site_url)}


def stage(r: dict, own: Iterable[str]) -> Optional[str]:
    """How far your site got in an answer that does not cite it. None when it is cited or nobody recorded the search."""
    if r.get("searched") not in ("0", "1") or r.get("cites") == "1":
        return None
    if r["searched"] == "0":
        return "no-search"
    return "not-cited" if any(is_own(u, own) for u in split_list(r.get("retrieved"))) else "not-retrieved"


def lost_gap(rows: List[dict], own: Iterable[str]) -> dict:
    """For each question the brand loses, the pages the answers read instead, and across questions the pages that
    keep coming back. Those pages are the competition, more than the brands they name. A lost answer has a
    lost_reason, or names the brand nowhere (mentions 0) when no reason was recorded."""
    own = {domain(d) for d in own}
    questions: Dict[str, dict] = {}
    pages: Dict[str, set] = {}
    found: Counter = Counter()  # sites in the results of the searches that did not find you, once per answer
    for r in rows:
        if not is_lost(r) or is_brand(r):
            continue
        pid = r.get("prompt_id") or r.get("prompt", "")
        q = questions.setdefault(pid, {"prompt_id": pid, "prompt": r.get("prompt", ""), "market": r.get("market", ""),
                                       "answers": 0, "no_sources": 0, "reasons": Counter(), "stages": Counter(), "pages": {}})
        q["answers"] += 1
        if r.get("lost_reason"):
            q["reasons"][r["lost_reason"]] += 1
        reached = stage(r, own)
        if reached:
            q["stages"][reached] += 1
        if reached == "not-retrieved":
            found.update({domain(u) for u in split_list(r.get("retrieved"))} - {""})
        urls = source_urls(r)
        if not urls:
            q["no_sources"] += 1  # answered from memory: one new page will not move it soon
        for u in urls:
            if is_own(u, own):
                continue
            q["pages"].setdefault(u, page_type(u))
            pages.setdefault(u, set()).add(pid)
    ranked = sorted(pages.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    return {
        "questions": [dict(q, reasons=dict(q["reasons"]), stages=dict(q["stages"]), pages=dict(sorted(q["pages"].items())))
                      for q in sorted(questions.values(), key=lambda q: str(q["prompt_id"]))],
        "pages": [{"url": u, "type": page_type(u), "domain": domain(u), "questions": sorted(ids)} for u, ids in ranked],
        "stages": dict(sum((q["stages"] for q in questions.values()), Counter())),
        "found_instead": found.most_common(15),
        "page_types": cited_page_types([{"sources": ";".join(q["pages"])} for q in questions.values()]),
    }


def format_gap(gap: dict) -> str:
    if not gap["questions"]:
        return "No lost answers: record lost_reason, or mentions 0, on the answers that do not pick the brand."
    lines = []
    for q in gap["questions"]:
        reasons = ", ".join(f"{k} {n}" for k, n in q["reasons"].items()) or "no reason recorded"
        lines.append(f"{q['prompt_id']} [{q['market'] or '-'}] {q['answers']} lost ({reasons}) · {q['prompt']}")
        if q["stages"]:
            lines.append("    " + ", ".join(f"{k} {n}" for k, n in q["stages"].items()))
        if q["no_sources"]:
            lines.append(f"    {q['no_sources']} answer(s) cited nothing: answered from memory, slow to move")
        lines += [f"    {kind:<11} {url}" for url, kind in q["pages"].items()]
    if gap["stages"]:
        lines.append("\nWhere those answers lost you (answers · what to work on):")
        lines += [f"  {gap['stages'][k]:>3}  {k}: {text}" for k, text in STAGES.items() if k in gap["stages"]]
    if gap["found_instead"]:
        lines.append("\nSites in the results of the searches that did not find you (answers · site):")
        lines += [f"  {n:>3}  {d}" for d, n in gap["found_instead"]]
    lines.append("\nPages read in most lost questions (questions · type · url):")
    lines += [f"  {len(p['questions']):>3}  {p['type']:<11} {p['url']}" for p in gap["pages"][:15]]
    if gap["page_types"]:
        lines.append("\nPage types read for lost questions (questions citing one):")
        lines += [f"  {n:>3}  {k}" for k, n in gap["page_types"]]
    return "\n".join(lines)


def _section(url: str) -> str:
    """Host plus a language prefix: example.com/es/ and example.com/en/ are two versions of the site."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return domain(url) + "/"
    first = parts.path.strip("/").split("/")[0].lower()
    lang = f"/{first}/" if re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", first) else "/"
    return domain(url) + lang


def cited_own(rows: List[dict], own: Iterable[str], resolve=None) -> dict:
    """Your own URLs the answers cite, counted once per answer, by version of the site. With `resolve(url)` ->
    (status, final_url), each URL is fetched once: ok, redirected (answers read an old address) or broken."""
    own = {domain(d) for d in own}
    counts: Counter = Counter()
    for r in rows:
        for u in source_urls(r):
            if is_own(u, own):
                counts[u] += 1
    urls = []
    for u, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):  # most cited first, then by URL
        entry = {"url": u, "citations": n, "section": _section(u)}
        if resolve:
            status, final = resolve(u)
            same = _bare(final) == _bare(u)
            if status in (401, 403):
                outcome = "sign-in"  # an API or app behind a login (an MCP endpoint): it exists, it is not a page
            elif status == 0 or status >= 400:
                outcome = "broken"
            else:
                outcome = "ok" if same else "redirected"
            entry.update(status=status, final_url=final, outcome=outcome)
        urls.append(entry)
    sections: Dict[str, Counter] = {}
    for e in urls:
        c = sections.setdefault(e["section"], Counter())
        c["citations"] += e["citations"]
        if "outcome" in e:
            c[e["outcome"]] += e["citations"]
    return {"urls": urls, "sections": {k: dict(v) for k, v in sorted(sections.items(), key=lambda kv: -kv[1]["citations"])}}


MIN_MOVED = 3  # below this, one dead link is a fix to make, not a sign the engines read an old site


def _bare(url: str) -> str:
    """Same page once the scheme, www., a trailing slash and index.html are set aside."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
    except ValueError:
        return url
    path = re.sub(r"/index\.html?$", "", parts.path).rstrip("/")
    return f"{domain(url)}{path}{'?' + parts.query if parts.query else ''}"  # fragment and port set aside


def format_cited(data: dict) -> str:
    if not data["urls"]:
        return "No answer cites your own site."
    lines = ["Own URLs cited (citations · outcome · url):"]
    for e in data["urls"]:
        outcome = e.get("outcome", "")
        moved = f" -> {e['final_url']}" if outcome == "redirected" else (f" ({e['status']})" if outcome in ("broken", "sign-in") else "")
        lines.append(f"  {e['citations']:>3}  {outcome:<10} {e['url']}{moved}")
    lines.append("\nBy version of the site:")
    for section, c in data["sections"].items():
        extra = ", ".join(f"{k} {c[k]}" for k in ("ok", "redirected", "broken", "sign-in") if c.get(k))
        lines.append(f"  {c['citations']:>3}  {section}{'  (' + extra + ')' if extra else ''}")
    moved = sum(c.get("redirected", 0) + c.get("broken", 0) for c in data["sections"].values())
    total = sum(c["citations"] for c in data["sections"].values())
    if moved * 2 >= total and moved >= MIN_MOVED:
        lines.append(f"\n{moved} of {total} citations reach old or broken URLs: the engines read an older version of "
                     "the site. Redirect each broken URL to its closest live page and make sure the search indexes "
                     "know the current URLs before writing new pages.")
    return "\n".join(lines)


def url_report(rows, cfg, site_url, results=(), site=None):
    """Observed source URLs by date and prompt. A repeated link counts once per answer."""
    expected = {}
    for family in ("prompts", "brand_prompts"):
        for prompt in cfg[family]:
            if prompt.get("expected_page"):
                expected[(family, str(prompt["id"]))] = prompt["expected_page"]
    domains = {domain(d) for d in cfg["own_domains"]} | {domain(site_url)}
    groups = {}
    seen = set()
    for r in rows:
        key = (r["date"], r["engine"], r["variant"], r["prompt_id"], mode(r))
        if not all(key) or not r["repetition"]:
            raise ValueError("urls requires date, engine, variant, prompt_id and repetition")
        datetime.date.fromisoformat(r["date"])
        identity = key + (r["repetition"],)
        if identity in seen:
            raise ValueError(f"duplicate observation: {identity}")
        seen.add(identity)
        groups.setdefault(key, []).append(r)

    output = []
    for key, answers in sorted(groups.items()):
        day, engine, variant, pid, asked = key
        family = "brand_prompts" if variant.split("-")[0] in ("brand", "marca") else "prompts"
        target = expected.get((family, pid))
        path = site_path(target, site_url) if target else None
        if target and not path:
            raise ValueError(f"expected_page must belong to this site: {target}")
        sources = Counter()
        matches = linked = reviewed = 0
        for row in answers:
            urls = {s.strip() for s in row.get("sources", "").split(";") if s.strip()}
            if not urls:
                continue
            reviewed += 1
            sources.update(urls)
            linked += any(domain(u) in domains for u in urls)
            if path:
                matches += any(urlsplit(u).hostname and site_path(u, site_url) == path for u in urls)
        findings = [{"rule": result.rule.id, "message": issue.message, "advisory": issue.advisory}
                    for result in results for issue in result.issues if path and issue.url == path]
        target_state = None
        if site is not None and path:
            page = site.pages.get(path)
            target_state = "missing" if page is None else ("indexable" if page.indexable else "noindex")
        output.append(dict(date=day, engine=engine, variant=variant, prompt_id=pid, asked=asked,
                           answers=len(answers), answers_with_sources=reviewed, own_links=linked,
                           expected_page=path, target_state=target_state, expected_hits=matches if path else None,
                           sources=dict(sorted(sources.items())), findings=findings))
    return output
