"""The only module that touches the network. Every live check takes a fetcher so tests can replace it."""
from __future__ import annotations

import random
import urllib.error
import urllib.request
from typing import Tuple

BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def cache_bust(url: str) -> str:
    """Append a random parameter: without it a CDN can serve a cached copy and hide a broken origin."""
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}cb={random.randrange(10**9)}"


def get(url: str, user_agent: str = BROWSER_UA, timeout: float = 20) -> Tuple[int, bytes]:
    """(status, body). Status 0 means no answer at all (DNS, timeout, TLS)."""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, b""


def headers(url: str, user_agent: str = BROWSER_UA, timeout: float = 20) -> Tuple[int, dict]:
    """(status, response headers with lowercase names). Status 0 means no answer at all."""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, {}


def resolve(url: str, user_agent: str = BROWSER_UA, timeout: float = 20) -> Tuple[int, str]:
    """(status, final URL after redirects). GET, never HEAD: servers often answer HEAD without their redirect
    rules. Status 0 means no answer at all."""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.geturl() or url
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 0, url


def get_text(url: str) -> str:
    status, body = get(url)
    if status != 200:
        raise RuntimeError(f"{url} answered {status}")
    return body.decode("utf-8", "replace")
