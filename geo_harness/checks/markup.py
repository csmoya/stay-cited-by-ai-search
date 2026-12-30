"""R27-R28: classic SEO hygiene read from the HTML on disk: a well-formed document and the accessibility basics.

Both help ordinary search, which answer engines often build on, and the people reading the page. Neither has a
measured effect on AI citations, so both warn by default.
"""
from __future__ import annotations

import re
from typing import List

from ..core import Context, Issue
from .pages import _per_page

_LOREM = re.compile(r"\blorem ipsum\b", re.I)


def _first(items: List[str]) -> str:
    return f" (first: {items[0]})" if items else ""


# R27 -----------------------------------------------------------------------------------------------
def html_basics(ctx: Context) -> List[Issue]:
    """A doctype, a declared charset, a language on <html>, a viewport for phones, one <title>, and no placeholder
    text. A missing title is R19's finding."""
    def judge(url, page):
        d, reasons = page.data, []
        if not d.doctype:
            reasons.append("no <!DOCTYPE html>")
        if not d.charset:
            reasons.append("no charset declared")
        if not d.lang:
            reasons.append("no lang on <html>")
        if d.viewport is None:
            reasons.append("no viewport meta")
        elif "width=device-width" not in d.viewport.replace(" ", "").lower():
            reasons.append(f"viewport '{d.viewport}' lacks width=device-width")
        if d.titles > 1:
            reasons.append(f"{d.titles} <title> elements")
        if _LOREM.search(d.text):
            reasons.append("placeholder text (lorem ipsum)")
        return reasons
    return _per_page(ctx.site.indexable, judge)


# R28 -----------------------------------------------------------------------------------------------
def accessibility(ctx: Context) -> List[Issue]:
    """Visible links and buttons have a name a screen reader can say (text, an image's alt, aria-label, title or an
    icon's <svg><title>), visible form fields have a label, and headings do not skip a level on the way down. Image
    alt text is R10's finding."""
    def judge(url, page):
        d, reasons = page.data, []
        links = [u for u in d.unnamed if u.startswith("a ")]
        buttons = [u for u in d.unnamed if u.startswith("button ")]
        if links:
            reasons.append(f"{len(links)} link(s) without a name{_first([u[2:] for u in links])}")
        if buttons:
            reasons.append(f"{len(buttons)} button(s) without a name")
        if d.unlabeled:
            reasons.append(f"{len(d.unlabeled)} form field(s) without a label{_first(d.unlabeled)}")
        jumps = [f"h{a} to h{b}" for a, b in zip(d.heading_levels, d.heading_levels[1:]) if b > a + 1]
        if jumps:
            reasons.append(f"heading jumps {jumps[0]}" + (f" and {len(jumps) - 1} more" if len(jumps) > 1 else ""))
        return reasons
    return _per_page(ctx.site.indexable, judge)
