"""Read one Search Console or Bing CSV at its native grain. Never infer a missing dimension."""
from __future__ import annotations

import csv
import datetime as dt
import io
import math
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from .urls import site_path

_HEADERS = {
    "page": ("page", "top pages", "página", "páginas principales", "pagina"),
    "date": ("date", "fecha"),
    "clicks": ("clicks", "clics"),
    "impressions": ("impressions", "impresiones"),
    "position": ("position", "posición", "posicion"),
    "citations": ("citations", "citas"),
    "cited_pages": ("cited pages", "páginas citadas"),
    "ctr": ("ctr", "avg. ctr"),
}
_NAMES = {alias: key for key, names in _HEADERS.items() for alias in names}


def export_text(path, *sheets: str) -> str:
    """The text of a CSV, or of the first sheet whose name starts with one of `sheets` in the zip Search Console exports."""
    path = Path(path)
    if path.suffix != ".zip":
        return path.read_bytes().decode("utf-8-sig")
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.lower().startswith(sheets)), None)
        if name is None:
            raise ValueError(f"{path} has no {sheets[0].capitalize()}.csv")
        return z.read(name).decode("utf-8-sig")


def _merge(a: dict, b: dict) -> dict:
    """Two URLs of one page (http and https, say): counts add up, position is weighted by impressions."""
    out = {k: a[k] + b[k] for k in ("clicks", "impressions")}
    if "position" in a:
        seen = out["impressions"]
        out["position"] = sum(r["position"] * (r["impressions"] if seen else 0.5) for r in (a, b)) / (seen or 1)
    return out


def _day(value: str) -> str:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"invalid date {value!r} (expected ISO or US month/day/year)")


def _page(value: str, site_url: str) -> str:
    u = urlsplit(value)
    if not (value.startswith("/") or (u.scheme in ("https", "http") and u.hostname)):
        raise ValueError(f"invalid page {value!r}")
    # Preserve foreign hosts in domain-wide exports. Only join this site's pages to the build.
    if site_url:
        return site_path(value, site_url) or value
    return value


def _count(value: str, key: str) -> int:
    if not value.isdecimal():
        raise ValueError(f"invalid {key}: {value!r} (expected an integer without separators)")
    return int(value)


def read_metrics(path, grain: str, site_url: str = "") -> dict:
    """Return records keyed by normalized page or day. Ignore the rounded CTR column."""
    dimension = "page" if grain == "pages" else "date"
    metrics = ("citations", "cited_pages") if grain == "bing-ai" else ("clicks", "impressions")
    records, raw_keys = {}, set()
    with io.StringIO(export_text(path, "pages", "páginas", "paginas"), newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = [_NAMES.get(s.strip().lower()) for s in next(reader, [])]
        fields = set(headers)
        required = {dimension, *metrics}
        allowed = set(required)
        if grain != "bing-ai":
            allowed.update(("ctr", "position"))
        if not required <= fields <= allowed or len(headers) != len(fields):
            raise ValueError(f"{path}: expected {grain} CSV with {', '.join(sorted(required))} "
                             "and no duplicate or extra dimensions")
        for raw in reader:
            if not raw:
                continue
            try:
                if len(raw) != len(headers):
                    raise ValueError("wrong number of columns")
                row = dict(zip(headers, (v.strip() for v in raw)))
                key = _page(row["page"], site_url) if dimension == "page" else _day(row["date"])
                # http and https of one URL are two rows in a real export; a page written twice by hand is a mistake
                if row[dimension] in raw_keys or (key in records and not row[dimension].startswith("http")):
                    raise ValueError(f"duplicate {dimension} {key!r}")
                raw_keys.add(row[dimension])
                record = {m: _count(row[m], m) for m in metrics}
                if "position" in row:
                    position = float(row["position"].replace(",", "."))
                    if not math.isfinite(position) or position < 0:
                        raise ValueError("invalid position")
                    record["position"] = position
                records[key] = _merge(records[key], record) if key in records else record
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
    if not records:
        raise ValueError(f"{path}: no data rows")
    return records


def metrics_report(path, grain, site_url=""):
    # Search Console's generative AI export has the columns of any Pages export and says nowhere that it is not one.
    rows = read_metrics(path, "pages" if grain == "google-ai" else grain, site_url)
    result = {"grain": grain, "records": rows}
    if grain == "google-ai":
        result.update(surface="Google generative AI features; already inside the general Search report: never add them",
                      clicks=sum(r["clicks"] for r in rows.values()),
                      impressions=sum(r["impressions"] for r in rows.values()),
                      pages=len(rows))
    elif grain != "pages":
        result.update(first_day=min(rows), last_day=max(rows), observed_days=len(rows))
        if grain == "bing-ai":
            result["citations"] = sum(r["citations"] for r in rows.values())
            result["mean_daily_cited_pages"] = sum(r["cited_pages"] for r in rows.values()) / len(rows)
        else:
            for field in ("clicks", "impressions"):
                result[field] = sum(r[field] for r in rows.values())
    return result
