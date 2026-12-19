"""A static site on disk: its pages (one per index.html) and its root files."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Dict, Optional

from .extract import PageData, extract


@dataclass
class Page:
    url: str
    file: Path
    ignore_classes: tuple = ()
    hidden_classes: tuple = ()

    @cached_property
    def html(self) -> str:
        return self.file.read_text(encoding="utf-8", errors="replace")

    @cached_property
    def data(self) -> PageData:
        return extract(self.html, self.ignore_classes, self.hidden_classes)

    @property
    def indexable(self) -> bool:
        return self.data.indexable


def url_for(site_dir: Path, index_file: Path) -> str:
    rel = index_file.relative_to(site_dir).parent.as_posix()
    return "/" if rel == "." else f"/{rel}/"


class Site:
    """Pages are directories with an index.html; /guides/x/ is guides/x/index.html."""

    def __init__(self, root: Path, ignore_classes=(), hidden_classes=(), ignore_paths=()):
        self.root = Path(root)
        if not self.root.is_dir():
            raise FileNotFoundError(f"{self.root} is not a directory")
        self.ignore_classes = tuple(ignore_classes)
        self.hidden_classes = tuple(hidden_classes)
        # Folders on disk that are never published (a local preview, a build cache): not pages of the site.
        self.ignore_paths = tuple(ignore_paths)

    @cached_property
    def pages(self) -> Dict[str, Page]:
        files = [f for f in sorted(self.root.rglob("index.html")) if not url_for(self.root, f).startswith(self.ignore_paths or ("\0",))]
        return {url_for(self.root, f): Page(url_for(self.root, f), f, self.ignore_classes, self.hidden_classes) for f in files}

    @property
    def indexable(self) -> Dict[str, Page]:
        return {u: p for u, p in self.pages.items() if p.indexable}

    def read(self, relpath: str) -> Optional[str]:
        p = self.root / relpath
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None

    def exists(self, relpath: str) -> bool:
        return (self.root / relpath).is_file()
