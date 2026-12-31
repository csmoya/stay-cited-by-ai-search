"""Load geo.json and merge it over the defaults. Everything site-specific lives in that file."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

from .urls import normalize_path, site_path

LEVELS = ("block", "warn", "off")

# Default level and parameters of every rule. docs/rules.md explains each one.
DEFAULT_RULES = {
    "R1": {"level": "block"},
    "R2": {"level": "warn", "must_contain": []},
    "R3": {"level": "off", "must_contain": []},
    "R4": {"level": "off", "must_contain": ["OAuth"]},
    "R5": {"level": "off"},
    "R6": {"level": "off", "mcp_url": None},
    "R7": {"level": "warn", "all_pages": False},
    "R8": {"level": "off", "path": "search-index.json"},
    "R9": {"level": "block", "data_nosnippet": "review"},
    "R10": {"level": "block", "min_words": 100},
    "R11": {"level": "block", "min_author_words": 30},
    "R12": {"level": "block", "exclude": []},
    "R13": {"level": "warn", "min_inbound": 2, "exclude_sources": [],
            "generic_anchors": ["here", "click here", "link", "more", "read more", "learn more", "see more", "guide",
                                "this guide", "the guide", "our guide", "another guide", "this other guide",
                                "another one", "this article", "this post", "this page",
                                "aquí", "haz clic aquí", "enlace", "más", "leer más", "ver más", "saber más",
                                "más información", "guía", "esta guía", "la guía", "nuestra guía", "otra guía",
                                "esta otra guía", "otra más", "este artículo", "esta página"]},
    "R14": {"level": "warn", "max_first_sentence_words": 35, "answer_class": None,
            "filler_openers": ["welcome", "in this guide", "in this article", "in this post"]},
    "R15": {"level": "warn", "min_sameas": 2, "target_sameas": 4},
    "R16": {"level": "block"},
    "R17": {"level": "block"},
    "R18": {"level": "block", "ignore": ["/cdn-cgi/"]},
    "R19": {"level": "block"},
    "R20": {"level": "block"},
    "R21": {"level": "block"},
    "R22": {"level": "warn", "min_specs": 3},
    "R23": {"level": "warn", "min_questions": 1},
    "R24": {"level": "warn"},
    "R25": {"level": "warn", "min_sources": 1, "exclude": []},
    "R26": {"level": "warn"},
    "R27": {"level": "warn"},
    "R28": {"level": "warn"},
    "R29": {"level": "warn"},
    "G1": {"level": "block"},
    "G2": {"level": "block"},
    "G3": {"level": "block", "inventory": None},
    "T1": {"level": "warn", "max_length": 60},
    "T2": {"level": "warn", "block_at": 0.45, "warn_at": 0.25},
    "C1": {"level": "warn"},
}

# Rules that judge one page against a bar. With `check --new PATH` they look only at the new pages and block:
# old pages below the bar are reported, new ones are not let in.
# T1 is not one of them: engines understand synonyms, so a title without the literal words is a warning.
NEW_PAGE_RULES = ("R13", "T2")

DEFAULTS = {
    "site": {"url": "https://example.com", "brand": "", "confused_with": []},
    "author": {"name": None, "page": None, "pages": None},
    "guides": [{"prefix": "/guides/", "lang": "en"}],
    "article_types": ["Article", "BlogPosting", "TechArticle", "NewsArticle"],
    "products": [],
    "ignore_link_classes": ["related", "next", "breadcrumbs"],
    "hidden_classes": [],
    "ignore_paths": [],
    "title_suffix": "",
    "target_queries": {},
    "entities": [],
    "reviewed_pairs": [],
    "planned": None,
    "coverage": {},
    "rules": DEFAULT_RULES,
    "live": {"samples": ["/"], "extra_hosts": {}, "profiles": []},
    "panel": {"engines": [], "personas": {}, "prompts": [], "brand_prompts": [], "own_domains": [], "aliases": [],
              "relevance_terms": []},
    "refreshes": {"log": "refreshes.jsonl", "measure_after_days": 60, "control_days": 90,
                  "min_impressions": 30, "substantial_change": 0.30},
}


class ConfigError(ValueError):
    pass


def _norm_key(key: str) -> str:
    return normalize_path(key) if key.startswith("/") else key


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class Config:
    """geo.json merged over DEFAULTS. `base_dir` resolves relative paths in the file."""

    def __init__(self, data: Optional[dict] = None, base_dir: Optional[Path] = None):
        self.data = deep_merge(DEFAULTS, data or {})
        self.base_dir = Path(base_dir or ".")
        self._validate()
        self._normalize_paths()

    def _normalize_paths(self):
        """/guides/x and /guides/x/ in geo.json name the same page."""
        d = self.data
        # A target query is a string, or {"query": ..., "also": [...]} when other searches land on the same page
        # (`queries` matches those too; T1 and T2 only read `query`). Other keys, such as a source, are kept for you.
        queries, self.also_queries = {}, {}
        for k, v in d["target_queries"].items():
            if k.startswith("_"):
                continue
            if isinstance(v, dict):
                if not isinstance(v.get("query"), str):
                    raise ConfigError(f'target_queries.{k} needs a "query" string, got {json.dumps(v)}')
                self.also_queries[_norm_key(k)] = list(v.get("also", []))
                v = v["query"]
            queries[_norm_key(k)] = v
        d["target_queries"] = queries
        for x in d["reviewed_pairs"]:
            # A pair written as a bare list used to be skipped in silence, so T2 kept warning about it.
            if not (isinstance(x, dict) and isinstance(x.get("pair"), list) and len(x["pair"]) == 2):
                raise ConfigError(f'reviewed_pairs entries are {{"pair": [a, b], "why": "..."}}, not {json.dumps(x)}')
        d["reviewed_pairs"] = [{**x, "pair": [normalize_path(u) for u in x["pair"]]} for x in d["reviewed_pairs"]]
        d["coverage"] = {t: {**s, "pages": [normalize_path(u) for u in s["pages"]]}
                         if isinstance(s, dict) and "pages" in s else s for t, s in d["coverage"].items()}
        if d["author"].get("page"):
            d["author"]["page"] = normalize_path(d["author"]["page"])
        for x in d["ignore_paths"]:
            # "_review" would also drop /_reviews/: a path from the root, closed with a slash, says which folder.
            if not (isinstance(x, str) and x.startswith("/") and x.endswith("/") and len(x) > 1):
                raise ConfigError(f'ignore_paths entries are folders from the root, like "/_review/", not {json.dumps(x)}')

    def _validate(self):
        for rid, params in self.data["rules"].items():
            if params.get("level") not in LEVELS:
                raise ConfigError(f"rules.{rid}.level must be one of {', '.join(LEVELS)}")
            # A bare string would exclude every path that starts with its first character.
            ex = params.get("exclude", [])
            if not (isinstance(ex, list) and all(isinstance(x, str) and x.startswith("/") for x in ex)):
                raise ConfigError(f'rules.{rid}.exclude is a list of path prefixes like ["/news/"], not {json.dumps(ex)}')
        url = self.site_url
        if not url.startswith(("http://", "https://")):
            raise ConfigError("site.url must start with http:// or https://")

    def __getitem__(self, key):
        return self.data[key]

    @property
    def site_url(self) -> str:
        return self.data["site"]["url"].rstrip("/")

    def site_path(self, href: str, page: str = "/") -> Optional[str]:
        """The site path `href` points to when found on `page`, or None if it leaves the site."""
        return site_path(href, self.site_url, page)

    @property
    def brand(self) -> str:
        return self.data["site"].get("brand", "")

    def rule(self, rid: str) -> dict:
        return self.data["rules"].get(rid, {"level": "off"})

    def level(self, rid: str) -> str:
        return self.rule(rid)["level"]

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else self.base_dir / p

    def guide_prefixes(self):
        return [g["prefix"] for g in self.data["guides"]]

    def lang_of(self, url: str) -> Optional[str]:
        for g in self.data["guides"]:
            if url.startswith(g["prefix"]):
                return g.get("lang")
        return None

    def is_guide(self, url: str) -> bool:
        return any(url.startswith(p) and url != p for p in self.guide_prefixes())


def find_config(site_dir: Path) -> Optional[Path]:
    """geo.json next to the site, or in its parent directory."""
    for d in (site_dir, site_dir.parent):
        p = d / "geo.json"
        if p.exists():
            return p
    return None


def load(path: Optional[Path]) -> Config:
    if path is None:
        return Config()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}") from e
    data = {k: v for k, v in data.items() if not k.startswith("_")}
    return Config(data, Path(path).resolve().parent)
