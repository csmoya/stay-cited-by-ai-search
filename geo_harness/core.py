"""The pieces every check shares: what it receives (Context) and what it returns (Issue)."""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence

from .config import Config
from .site import Site


@dataclass(frozen=True)
class Issue:
    """One problem. An advisory issue only warns, even when its rule blocks."""
    message: str
    advisory: bool = False
    url: Optional[str] = None


def advisory(message: str) -> Issue:
    return Issue(message, advisory=True)


@dataclass
class Context:
    site: Site
    config: Config
    today: datetime.date = field(default_factory=datetime.date.today)
    new_paths: Sequence[str] = ()
    fetch: Optional[Callable[[str], str]] = None  # used only by G3 when the inventory is a URL

    def params(self, rid: str) -> dict:
        return self.config.rule(rid)


CheckFn = Callable[[Context], List[Issue]]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    check: CheckFn
    group: str
    evidence: str  # one of rules.EVIDENCE


def summarize(urls_with_reasons: List[str]) -> List[Issue]:
    """Retain every finding. Only the terminal renderer shortens long lists."""
    return [Issue(message) for message in urls_with_reasons]
