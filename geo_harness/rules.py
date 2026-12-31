"""The rule registry and the runner. Adding a rule: a function returning issues, a line here, a row in docs/rules.md."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from .checks import cannibalization, coverage, discovery, entities, head, links, markup, pages, products, publishing, titles
from .config import NEW_PAGE_RULES
from .core import Context, Issue, Rule

# What backs a rule. None of the four promises a citation.
EVIDENCE = {
    "measured": "an experiment changed this and the citations changed",
    "association": "cited pages have it more often; nobody has shown it is the cause",
    "documented": "a search engine documents the mechanism; its effect on AI citations is not measured",
    "judgement": "our own reason, no outside proof",
}
RULES: List[Rule] = [
    Rule("R1", "robots.txt declares Content-Signal and the sitemap", discovery.robots, "discovery", "judgement"),
    Rule("R2", "llms.txt names the brand and disambiguates look-alikes", discovery.llms_txt, "discovery", "judgement"),
    Rule("R3", "agents.md gives an assistant the steps to use the site", discovery.agents_md, "discovery", "judgement"),
    Rule("R4", "auth.md explains authentication to agents", discovery.auth_md, "discovery", "judgement"),
    Rule("R5", ".well-known/ai-catalog.json lists resources with queries", discovery.ai_catalog, "discovery", "judgement"),
    Rule("R6", ".well-known/mcp/server-card.json points at the MCP server", discovery.mcp_server_card, "discovery", "judgement"),
    Rule("R7", "Markdown mirror (index.md) for agents", discovery.markdown_mirror, "discovery", "judgement"),
    Rule("R8", "search index for agents is present and fresh", discovery.search_index, "discovery", "judgement"),
    Rule("R9", "no indexable page blocks snippets", pages.snippet_eligible, "pages", "documented"),
    Rule("R10", "content is text: a visible h1, enough words, alt on every img", pages.text_content, "pages", "documented"),
    Rule("R11", "articles name their author and link to a real author page", pages.authorship, "pages", "documented"),
    Rule("R12", "honest dates; sitemap lastmod = dateModified", pages.honest_dates, "pages", "documented"),
    Rule("R13", "each guide gets enough prose links from other pages", pages.inbound_links, "pages", "documented"),
    Rule("R14", "each guide opens with a short answer", pages.answer_first, "pages", "judgement"),
    Rule("R15", "home page declares the Organization with sameAs", pages.entity, "pages", "documented"),
    Rule("R16", "every JSON-LD block is valid JSON", pages.valid_jsonld, "pages", "documented"),
    Rule("R17", "each page has one canonical and it is its own", head.canonical, "pages", "documented"),
    Rule("R18", "internal links lead to pages that exist", links.internal_links, "pages", "documented"),
    Rule("R19", "every page has its own title and description", head.titles_and_descriptions, "pages", "documented"),
    Rule("R20", "hreflang alternates are complete and reciprocal", head.hreflang, "pages", "documented"),
    Rule("R21", "product pages state one offer and show the price as text", products.offer, "products", "documented"),
    Rule("R22", "product pages show their specs as text", products.specs, "products", "judgement"),
    Rule("R23", "product pages answer buyer questions on the page", products.buyer_questions, "products", "judgement"),
    Rule("R24", "one @id per entity, defined, with one type and one logo", entities.entity_graph, "entities", "judgement"),
    Rule("R25", "guides and articles link to outside sources", entities.cited_sources, "entities", "judgement"),
    Rule("R26", "JSON-LD headline, product name and FAQ questions are on the page", entities.markup_matches_page,
         "entities", "documented"),
    Rule("R27", "a well-formed document: doctype, charset, lang, viewport, one title", markup.html_basics,
         "classic", "documented"),
    Rule("R28", "links, buttons and fields have names; headings do not skip levels", markup.accessibility,
         "classic", "documented"),
    Rule("R29", "one prose link text leads to one page", pages.anchor_conflicts, "pages", "judgement"),
    Rule("G1", "sitemap lists exactly the indexable pages on disk", publishing.sitemap_matches_disk, "publish", "documented"),
    Rule("G2", "no sitemap page carries noindex", publishing.no_noindex_in_sitemap, "publish", "documented"),
    Rule("G3", "no live page disappears with this publish", publishing.no_page_disappears, "publish", "judgement"),
    Rule("T1", "guide titles are short and contain the target query", titles.title_gate, "content", "association"),
    Rule("T2", "no two guides compete for the same search", cannibalization.cannibalization, "content", "judgement"),
    Rule("C1", "priority topics cover their sub-questions", coverage.subquestion_coverage, "content", "judgement"),
]
BY_ID = {r.id: r for r in RULES}


@dataclass
class Result:
    rule: Rule
    level: str                      # block | warn | off
    status: str                     # pass | fail | warn | off | error
    issues: List[Issue] = field(default_factory=list)

    @property
    def blocking(self) -> bool:
        return self.status in ("fail", "error")


def effective_level(ctx: Context, rid: str) -> str:
    level = ctx.config.level(rid)
    if ctx.new_paths and rid in NEW_PAGE_RULES and level != "off":
        return "block"
    return level


def status_of(level: str, issues: Sequence[Issue]) -> str:
    if not issues:
        return "pass"
    if level == "block" and any(not i.advisory for i in issues):
        return "fail"
    return "warn"


def run_rule(ctx: Context, rule: Rule) -> Result:
    level = effective_level(ctx, rule.id)
    if level == "off":
        return Result(rule, level, "off")
    try:
        issues = rule.check(ctx)
    except Exception as e:  # a check that cannot run must not pass silently
        msg = Issue(f"could not run: {type(e).__name__}: {e}")
        return Result(rule, level, "error" if level == "block" else "warn", [msg])
    return Result(rule, level, status_of(level, issues), issues)


def run(ctx: Context, only: Optional[Sequence[str]] = None) -> List[Result]:
    wanted = [r for r in RULES if not only or r.id in only]
    return [run_rule(ctx, r) for r in wanted]
