"""L3-L5: classic SEO measured on the live site: security headers, content that needs JavaScript, and Core Web Vitals.

These help ordinary search and the reader; their effect on AI citations is not measured. The two that need a browser
(render, vitals) use Chrome and Lighthouse if they are on the machine and say "not measured" when they are not, so a
missing tool never passes in silence.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from typing import Callable, Dict, List, Optional, Tuple

from . import http
from ..extract import extract, words

NOT_MEASURED = "not measured"


# L3 security headers ------------------------------------------------------------------------------
def header_problems(url: str, status: int, h: Dict[str, str]) -> List[str]:
    """What a page's response lacks: HSTS on https, protection against framing, nosniff and a referrer policy."""
    if status != 200:
        return [f"answered {status}"]
    missing = []
    if url.startswith("https://"):
        hsts = h.get("strict-transport-security", "")
        age = next((int(p.split("=", 1)[1]) for p in hsts.replace(" ", "").split(";")
                    if p.lower().startswith("max-age=") and p.split("=", 1)[1].isdigit()), 0)
        if age < 15552000:  # six months, the floor browsers and audits expect
            missing.append("Strict-Transport-Security (max-age of 6 months or more)")
    if "frame-ancestors" not in h.get("content-security-policy", "").lower() and "x-frame-options" not in h:
        missing.append("X-Frame-Options or CSP frame-ancestors")
    if h.get("x-content-type-options", "").lower() != "nosniff":
        missing.append("X-Content-Type-Options: nosniff")
    if "referrer-policy" not in h:
        missing.append("Referrer-Policy")
    return missing


def check_headers(urls: List[str], fetch: Callable[[str], Tuple[int, dict]] = None) -> List[str]:
    fetch = fetch or (lambda u: http.headers(http.cache_bust(u)))
    out = []
    for url in urls:
        status, h = fetch(url)
        problems = header_problems(url, status, h)
        if problems:
            out.append(f"{url}: {'; '.join(problems)}")
    return out


# L4 content that needs JavaScript -----------------------------------------------------------------
MIN_EXTRA_WORDS = 50
MIN_RATIO = 1.25


def find_chrome() -> Optional[str]:
    env = os.environ.get("CHROME_BIN")
    if env and Path(env).exists():
        return env
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if Path(mac).exists():
        return mac
    return next((p for p in map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "chrome")) if p), None)


def render_verdict(raw_html: str, rendered_html: str) -> Optional[str]:
    """The problem when the page's own words or its h1 appear only after scripts run, or None."""
    raw, rendered = extract(raw_html), extract(rendered_html)
    n_raw, n_rendered = len(words(raw.content_text)), len(words(rendered.content_text))
    if rendered.h1 and not raw.h1:
        return f"the h1 appears only after JavaScript ({rendered.h1[0][:60]})"
    if n_rendered - n_raw >= MIN_EXTRA_WORDS and n_rendered >= n_raw * MIN_RATIO:
        return f"{n_rendered - n_raw} of {n_rendered} words appear only after JavaScript"
    return None


def _dump_dom(chrome: str, url: str) -> str:
    with tempfile.TemporaryDirectory() as profile:
        r = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                            "--virtual-time-budget=8000", "--dump-dom", url], capture_output=True, text=True, timeout=90)
    # Chrome on macOS can crash while shutting down after printing a complete DOM: judge the output, not the exit code.
    if "<html" not in r.stdout.lower():
        raise RuntimeError((r.stderr or "no output").strip()[-200:])
    return r.stdout


def _is_html(body: bytes) -> bool:
    return b"<html" in body[:2000].lower()


def check_render(urls: List[str], fetch=None, dump=None, chrome=None) -> Tuple[List[str], Optional[str]]:
    """(problems, why not measured). Answer engines' crawlers read the HTML as served and do not run scripts."""
    chrome = chrome or find_chrome()
    if dump is None and chrome is None:
        return [], f"{NOT_MEASURED}: no Chrome found (set CHROME_BIN)"
    fetch = fetch or (lambda u: http.get(http.cache_bust(u)))
    dump = dump or (lambda u: _dump_dom(chrome, u))
    out = []
    for url in urls:
        status, body = fetch(url)
        if status != 200:
            out.append(f"{url}: answered {status}")
            continue
        if not _is_html(body):
            continue  # llms.txt, feeds: nothing for scripts to add
        try:
            problem = render_verdict(body.decode("utf-8", "replace"), dump(url))
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            problem = f"{NOT_MEASURED}: Chrome failed ({e})"
        if problem:
            out.append(f"{url}: {problem}")
    return out, None


# L5 Core Web Vitals (lab) -------------------------------------------------------------------------
# Google's "good" thresholds. TBT stands in for INP, which a lab run cannot measure.
GOOD = {"lcp_ms": 2500, "cls": 0.1, "tbt_ms": 200}


def find_lighthouse() -> Optional[List[str]]:
    env = os.environ.get("LIGHTHOUSE_BIN")
    if env and Path(env).exists():
        return ["node", env] if env.endswith(".js") else [env]
    found = shutil.which("lighthouse")
    if found:
        return [found]
    cached = sorted(glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/lighthouse/cli/index.js")),
                    key=os.path.getmtime, reverse=True)
    return ["node", cached[0]] if cached else None


def vitals_from_report(report: dict) -> dict:
    a = report["audits"]
    return {"score": round(report["categories"]["performance"]["score"] * 100),
            "lcp_ms": round(a["largest-contentful-paint"]["numericValue"]),
            "cls": round(a["cumulative-layout-shift"]["numericValue"], 3),
            "tbt_ms": round(a["total-blocking-time"]["numericValue"])}


def vitals_problems(v: dict) -> List[str]:
    names = {"lcp_ms": ("LCP", " ms"), "cls": ("CLS", ""), "tbt_ms": ("TBT", " ms")}
    return [f"{names[k][0]} {v[k]}{names[k][1]} (good is {limit}{names[k][1]} or less)"
            for k, limit in GOOD.items() if v[k] > limit]


def _lighthouse(cmd: List[str], url: str, desktop: bool) -> dict:
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "r.json"
        run = cmd + [url, "--only-categories=performance", "--output=json", f"--output-path={out}",
                     "--chrome-flags=--headless=new", "--quiet"] + (["--preset=desktop"] if desktop else [])
        r = subprocess.run(run, capture_output=True, text=True, timeout=300)
        if not out.exists():
            raise RuntimeError("no report: " + (r.stderr or r.stdout)[-200:])
        report = json.loads(out.read_text())
    if report.get("runtimeError"):
        raise RuntimeError(report["runtimeError"].get("message", "Lighthouse error"))
    return vitals_from_report(report)


def check_vitals(urls: List[str], measure=None, cmd=None) -> Tuple[List[str], List[str], Optional[str]]:
    """(lines to show, problems, why not measured). One mobile and one desktop run per page: a lab reading, not
    what visitors get (that is Search Console's Core Web Vitals report)."""
    cmd = cmd or find_lighthouse()
    if measure is None and cmd is None:
        return [], [], f"{NOT_MEASURED}: no Lighthouse found (npm i -g lighthouse, or LIGHTHOUSE_BIN)"
    measure = measure or (lambda u, desktop: _lighthouse(cmd, u, desktop))
    lines, problems = [], []
    for url in urls:
        if PurePosixPath(urlparse(url).path).suffix not in ("", ".html", ".htm"):
            continue  # llms.txt and the like: Lighthouse only measures pages
        for desktop in (False, True):
            label = "desktop" if desktop else "mobile"
            try:
                v = measure(url, desktop)
            except (RuntimeError, subprocess.TimeoutExpired, KeyError, ValueError) as e:
                problems.append(f"{url} {label}: {NOT_MEASURED} ({e})")
                continue
            lines.append(f"{url} {label}: score {v['score']}, LCP {v['lcp_ms']} ms, CLS {v['cls']}, TBT {v['tbt_ms']} ms")
            problems += [f"{url} {label}: {p}" for p in vitals_problems(v)]
    return lines, problems, None
