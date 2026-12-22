"""Build small sites on disk for tests. No network, no shared state."""
import datetime
import json
import shutil
import tempfile
from pathlib import Path

from geo_harness.config import Config
from geo_harness.core import Context
from geo_harness.site import Site

TODAY = datetime.date(2026, 12, 11)
WORDS = " ".join(["word"] * 120)
BASE_CONFIG = {
    "site": {"url": "https://example.com", "brand": "Acme Notes"},
    "author": {"name": "Ada Park", "page": "/about/ada/"},
    "guides": [{"prefix": "/guides/", "lang": "en"}],
}


AUTHOR_WORDS = " ".join(["bio"] * 40)


def author_page(body=AUTHOR_WORDS, jsonld=({"@type": "Person", "name": "Ada Park"},), **kw):
    return page(title="Ada Park", h1="Ada Park", body=f"<p>{body}</p>", jsonld=jsonld, **kw)


def page(title="Title", body="", jsonld=(), robots=None, h1="Heading", head=""):
    meta = f'<meta name="robots" content="{robots}">' if robots else ""
    scripts = "".join(f'<script type="application/ld+json">{json.dumps(o)}</script>' for o in jsonld)
    h1_html = f"<h1>{h1}</h1>" if h1 else ""
    return f"<html><head><title>{title}</title>{meta}{scripts}{head}</head><body>{h1_html}{body}</body></html>"


def article(published="2026-01-01", modified="2026-02-01", author=True):
    obj = {"@type": "Article", "datePublished": published, "dateModified": modified}
    if author:
        obj["author"] = {"@type": "Person", "name": "Ada Park"}
    return obj


def guide(body_paragraphs, links=(), answer="Short answer here.", jsonld=None, title="Guide"):
    links_html = " ".join(f'<a href="{h}">about {h}</a>' for h in links)
    body = (f'<article><h1>{title}</h1><p class="answer">{answer}</p>'
            f'<p>By <a href="/about/ada/">Ada Park</a>. {links_html} {body_paragraphs}</p></article>')
    return page(title=title, body=body, jsonld=[jsonld or article()], h1=None)


class SiteCase:
    """Mixin for unittest.TestCase: self.site_dir(files) writes files into a temp dir."""

    def site_dir(self, files):
        root = Path(tempfile.mkdtemp(prefix="geo-test-"))
        self.addCleanup(shutil.rmtree, root, True)
        for rel, text in files.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        return root

    def ctx(self, files, config=None, new=(), fetch=None):
        root = self.site_dir(files)
        data = json.loads(json.dumps(BASE_CONFIG))
        for k, v in (config or {}).items():
            data[k] = v
        cfg = Config(data, root)
        return Context(Site(root, cfg["ignore_link_classes"], cfg["hidden_classes"], cfg["ignore_paths"]), cfg, TODAY, list(new), fetch)
