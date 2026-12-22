"""Sentences already on the site that could link to the guides close to page one.

A guide at position 4 to 20 is where one more good link can matter: above that there is little to win, and further
down it takes more than links. For each of those guides this looks in the prose of the others for a phrase the guide
is about (its target queries, title, h1 or address) that is not linked yet. It proposes and never edits: a person
decides whether the link helps whoever is reading that sentence.

A Search Console export does not say which query brings each page, so the phrases come from the pages themselves:
  - A phrase is a run of consecutive words, two of them at least with meaning. The longest one wins.
  - A phrase inside the target query of another guide is that guide's: linking it here would make the two compete.
  - Outside target queries, a phrase that fits several guides, or made only of words most guides use, says little
    about any of them and is left out.
The opening paragraph is left alone, because it is the answer that gets quoted.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List, Set, Tuple

from .checks.pages import inbound_anchors, is_generic, prose_sources
from .checks.titles import STOPWORDS, clean_title, normalize
from .core import Context
from .site import Page

FIRST, NEAR = 4, 20
SHOWN = 3     # sentences printed per guide; the JSON has them all
LONGEST = 12  # words in a phrase
COMMON = 1 / 3  # a word in more than this share of the guides is the topic of the site, not of one guide
Gram = Tuple[str, ...]
_SENTENCE = re.compile(r"(?<=[.!?:…])\s+|\n")
_RUN = re.compile(r"[\w\s'’-]+")  # no phrase runs across a comma, a quote or a bracket
# Words that hold a sentence together and are not about anything. Titles (T1) need a shorter list.
_FILLER = STOPWORDS | set("""
    all also any are be been before after but could did each else even every few get gets had has have he her here his if
    into its just let like long make makes many may more most much new no not now off one only other our out over own per same
    say says see she should so some still such than that their them then there these they this those too two up us use uses
    used using very was we were when where which while who why will without would happens happen
    al algo antes asi aun cada casi cual cuando cuanto cuanta desde despues donde dos e el ella ellas ellos entre era eres es esa
    ese eso esta estan este esto estos esas esos estas fue ha hace hacer han hasta hay he la le les lo mas me mejor mientras
    mismo misma mucho muy nada ni no nos nuevo nueva nuestra nuestro otra otras otro otros pero poco porque puede pueden puedes
    pues quien se sea ser si sido sigue sin sobre solo son soy su sus tal tambien tan tanto te ti tiene tienen tienes toda todas
    todo todos tras tuyo unas unos usar uso va van vez ya yo queda quedan pasa sale
    """.split())


def _words(text: str) -> List[List[Tuple[str, int, int]]]:
    """The words of each run of text without punctuation, with where they start and end."""
    return [[(normalize(m.group()), run.start() + m.start(), run.start() + m.end())
             for m in re.finditer(r"\w+", run.group())] for run in _RUN.finditer(text)]


def _grams(text: str) -> Dict[Gram, Tuple[int, int]]:
    """{run of words that starts and ends with meaning, and has two such words: where it is in the text}."""
    out: Dict[Gram, Tuple[int, int]] = {}
    for run in _words(text):
        useful = [w not in _FILLER and not w.isdigit() for w, _, _ in run]
        for i in range(len(run)):
            for j in range(i + 2, min(len(run), i + LONGEST) + 1):
                if useful[i] and useful[j - 1] and run[i][0] != run[j - 1][0]:
                    out.setdefault(tuple(w for w, _, _ in run[i:j]), (run[i][1], run[j - 1][2]))
    return out


def phrases(ctx: Context) -> Dict[str, Set[Gram]]:
    """{guide: the phrases that are about it and about no other guide in its language}."""
    config = ctx.config
    guides = {u: p for u, p in ctx.site.indexable.items() if config.is_guide(u)}
    searched, said, vocabulary = {}, {}, {}
    fits: Dict[str, Counter] = {}      # language: guides that each phrase is about
    wanted: Dict[str, Counter] = {}    # language: guides whose target queries have it
    spread: Dict[str, Counter] = {}    # language: guides that use each word
    size = Counter(config.lang_of(u) for u in guides)
    for url, page in guides.items():
        lang = config.lang_of(url)
        queries = [config["target_queries"].get(url, ""), *config.also_queries.get(url, [])]
        slug = url.strip("/").split("/")[-1].replace("-", " ")
        searched[url] = {g for q in queries for g in _grams(q)}
        said[url] = {g for t in [clean_title(page.data.title, config["title_suffix"]), *page.data.h1, slug] for g in _grams(t)}
        vocabulary[url] = {w for run in _words(page.data.prose_text) for w, _, _ in run}
        for counts, items in ((fits, searched[url] | said[url]), (wanted, searched[url]), (spread, vocabulary[url])):
            counts.setdefault(lang, Counter()).update(items)
    out = {}
    for url in guides:
        lang = config.lang_of(url)

        def is_its_own(g):
            if g in searched[url]:
                return wanted[lang][g] == 1
            return fits[lang][g] == 1 \
                and any(w not in _FILLER and spread[lang][w] <= max(2, COMMON * size[lang]) for w in g)
        out[url] = {g for g in searched[url] | said[url] if is_its_own(g)}
    return out


def _sentences(page: Page) -> List[str]:
    """The prose of a page, minus its opening paragraph. A link splits its sentence: no phrase runs across it."""
    blocks = list(page.data.prose_blocks)
    answer = (page.data.first_paragraph or ("", ""))[1]
    for i, block in enumerate(blocks):
        start = " ".join(block.split("\n")[0].split())
        if start and answer.startswith(start):
            del blocks[i]
            break
    return [s for b in blocks for s in (s.strip(" ;,.").lstrip(")").rstrip("(") for s in _SENTENCE.split(b)) if s]


def _index(page: Page) -> Dict[Gram, dict]:
    """{phrase: the first sentence of the page that has it}. A phrase that is the whole sentence is a label."""
    out: Dict[Gram, dict] = {}
    for sentence in _sentences(page):
        for gram, (start, end) in _grams(sentence).items():
            if len(re.findall(r"\w+", sentence)) > len(gram):
                out.setdefault(gram, {"anchor": sentence[start:end], "sentence": sentence})
    return out


def suggest(ctx: Context, metrics: Dict[str, dict], frozen: Dict[str, str], near: int = NEAR) -> List[dict]:
    """The guides at position 4 to `near`, most seen first, with their links and the sentences that could link to them."""
    if not all("position" in r for r in metrics.values()):
        raise ValueError("the pages export has no position column")
    targets = [u for u in ctx.site.indexable if ctx.config.is_guide(u) and FIRST <= metrics.get(u, {}).get("position", 0) <= near]
    found, about = inbound_anchors(ctx, targets), phrases(ctx)
    sources = {u: _index(p) for u, p in prose_sources(ctx).items()}
    out = []
    for target in sorted(targets, key=lambda u: -metrics[u]["impressions"]):
        rows = []
        for source, index in sources.items():
            if source == target or source in found[target] or ctx.config.lang_of(source) != ctx.config.lang_of(target):
                continue
            hits = about[target] & index.keys()
            if hits:
                rows.append({"source": source, **index[max(hits, key=lambda g: (len(g), g))], "impressions": metrics.get(source, {}).get("impressions", 0),
                             "frozen": frozen.get(source)})
        out.append({"guide": target, "position": metrics[target]["position"], "impressions": metrics[target]["impressions"],
                    "links": len(found[target]), "frozen": frozen.get(target),
                    "vague": [{"source": s, "anchor": t} for s, ts in found[target].items() for t in ts if is_generic(ctx, t)],
                    "suggestions": sorted(rows, key=lambda r: (-r["impressions"], r["source"]))})
    return out


def format_suggestions(data: List[dict], near: int = NEAR, top: int = 10) -> str:
    useful = [g for g in data if g["vague"] or g["suggestions"]]
    lines = [f"Guides at position {FIRST} to {near}: {len(data)}. With something to link: {len(useful)}."]
    for g in useful[:top]:
        lines += ["", f"{g['guide']}  pos {g['position']:.1f} · {g['impressions']} impressions · {g['links']} prose link(s)"]
        if g["frozen"]:
            lines.append(f"    frozen, leave it for now: {g['frozen']}")
        lines += [f"    reword '{v['anchor']}' in {v['source']}" for v in g["vague"]]
        for r in g["suggestions"][:SHOWN]:
            shown = r["sentence"].replace(r["anchor"], f"[{r['anchor']}]", 1)
            lines.append(f"    from {r['source']}: {shown}" + (f"  (frozen: {r['frozen']})" if r["frozen"] else ""))
        if len(g["suggestions"]) > SHOWN:
            lines.append(f"    and {len(g['suggestions']) - SHOWN} more (--format json)")
    if len(useful) > top:
        lines += ["", f"{len(useful) - top} more guide(s) (--top {len(useful)})"]
    return "\n".join(lines)
