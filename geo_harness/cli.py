"""Command line: python3 -m geo_harness <command> ..."""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__, collect, fanout, panel, plan, report
from .config import Config, ConfigError, find_config, load
from .cohorts import cohorts
from .core import Context
from .exports import metrics_report
from .live import bots, classic, http, profiles
from .refreshes import RefreshLog, read_export
from .rules import EVIDENCE, RULES, run
from .site import Site
from .checks.pages import home_sameas
from .checks.publishing import inventory_lines


def _config_for(args, site_dir: Optional[Path] = None) -> Config:
    path = Path(args.config) if args.config else None
    if path is None and site_dir is not None:
        path = find_config(site_dir)
    if path is None and Path("geo.json").exists():
        path = Path("geo.json")
    return load(path)


def _today(args) -> datetime.date:
    return datetime.date.fromisoformat(args.today) if getattr(args, "today", None) else datetime.date.today()


def _norm(path: str) -> str:
    return "/" + path.strip("/") + "/" if path.strip("/") else "/"


def _context(args) -> Context:
    site_dir = Path(args.site)
    config = _config_for(args, site_dir)
    site = Site(site_dir, config["ignore_link_classes"], config["hidden_classes"], config["ignore_paths"])
    new = [_norm(p) for p in (getattr(args, "new", None) or [])]
    return Context(site, config, _today(args), new, fetch=http.get_text)


# --- commands -------------------------------------------------------------------------------------
def cmd_check(args) -> int:
    ctx = _context(args)
    only = [x.strip().upper() for x in args.only.split(",")] if args.only else None
    results = run(ctx, only)
    title = f"geo-harness · {ctx.config.brand or ctx.config.site_url} · {args.site} · {ctx.today.isoformat()}"
    if ctx.new_paths:
        title += f" · new: {', '.join(ctx.new_paths)}"
    if args.format == "json":
        print(report.as_json(results))
    elif args.format == "md":
        print(report.markdown(results, title))
    else:
        print(report.text(results, title, show_off=args.show_off))
    if args.md:
        Path(args.md).write_text(report.markdown(results, title), encoding="utf-8")
    return 1 if any(r.blocking for r in results) else 0


def cmd_inventory(args) -> int:
    ctx = _context(args)
    if args.entity:
        from .checks.cannibalization import candidates
        from .checks.titles import content_words
        e = args.entity.lower()
        tokens = set(content_words(e.replace("-", " ")))
        slug = "-".join(e.replace("-", " ").split())
        for url, c in sorted(candidates(ctx).items()):
            if (tokens and tokens <= c.words) or slug in url.lower():
                print(f"{url}  '{c.title}'" + (f"  query: {c.query}" if c.query else ""))
        return 0
    print("\n".join(inventory_lines(ctx)))
    return 0


def cmd_queries(args) -> int:
    from . import queries
    data = queries.review(_context(args), queries.read_queries(args.export), args.near)
    print(json.dumps(data, indent=2, ensure_ascii=False) if args.format == "json" else queries.format_review(data))
    return 0


def cmd_links(args) -> int:
    from . import internal_links
    from .queries import read_queries
    ctx = _context(args)
    settings = ctx.config["refreshes"]
    frozen = RefreshLog(ctx.config.path(settings["log"]), ctx.site, settings, ctx.today).frozen()
    pages, searches = read_export(args.export, ctx.config.site_url), []
    if args.export.endswith(".zip"):  # a Pages.csv has no queries
        try:
            searches = read_queries(args.export)
        except ValueError as exc:
            print(f"Going on without the queries: {exc}", file=sys.stderr)
    data = internal_links.suggest(ctx, pages, frozen, args.near, searches)
    print(json.dumps(data, indent=2, ensure_ascii=False) if args.format == "json"
          else internal_links.format_suggestions(data, args.near, args.top))
    return 0


def cmd_plan(args) -> int:
    from . import queries
    ctx = _context(args)
    config, settings = ctx.config, ctx.config["refreshes"]
    rows = _answered([r for path in args.csv for r in panel.read_csv(path)], ("prompt_id", "repetition", "sources"))
    if args.csv and not rows:
        print("No answered rows (record mentions or cites as 0 or 1).")
        return 1
    searches = queries.read_queries(args.queries) if args.queries else []
    data = plan.build(run(ctx), rows, config["panel"], panel.own_domains_of(config["panel"], config.site_url),
                      config.site_path, config.brand, queries.review(ctx, searches), searches,
                      [m for path in args.previous for m in plan.read_plan(path, ctx.today)],
                      RefreshLog(config.path(settings["log"]), ctx.site, settings, ctx.today).frozen(),
                      ctx.today, args.top, settings["min_impressions"])
    text = json.dumps(data, indent=2, ensure_ascii=False)
    if args.save:
        try:
            with open(args.save, "x", encoding="utf-8") as f:  # an old plan holds approvals: never write over it
                f.write(text + "\n")
        except FileExistsError:
            print(f"{args.save} already exists: save each plan in its own file")
            return 2
    print(text if args.format == "json" else plan.format_plan(data))
    return 0


def cmd_rules(args) -> int:
    config = _config_for(args)
    for r in RULES:
        print(f"{r.id:<4} {config.level(r.id):<6} {r.evidence:<12} {r.group:<10} {r.title}")
    print("\n" + "\n".join(f"{k}: {v}" for k, v in EVIDENCE.items()))
    return 0


def cmd_bots(args) -> int:
    config = _config_for(args)
    samples = bots.samples_from_config(config)
    problems = bots.check(samples, robots_only=args.robots_only, articles=config["live"].get("articles"))
    for p in problems:
        print(f"FAIL {p}")
    pages = sum(len(v) for v in samples.values())
    print(f"{len(problems)} problem(s)" if problems else f"ok: {len(bots.BOTS)} bots read {pages} sample page(s)")
    return 1 if problems else 0


def _sample_urls(args) -> list:
    return [host + path for host, paths in bots.samples_from_config(_config_for(args)).items() for path in paths]


def _report(problems, ok: str, skipped=None) -> int:
    """Exit 0 clean, 1 problems, 2 not measured: a missing tool is never a pass."""
    if skipped:
        print(skipped)
        return 2
    for p in problems:
        print(f"warn {p}")
    print(f"{len(problems)} problem(s)" if problems else ok)
    return 1 if problems else 0


def cmd_headers(args) -> int:
    urls = _sample_urls(args)
    return _report(classic.check_headers(urls), f"ok: security headers on {len(urls)} sample page(s)")


def cmd_render(args) -> int:
    urls = _sample_urls(args)
    problems, skipped = classic.check_render(urls)
    return _report(problems, f"ok: the text of {len(urls)} sample page(s) is in the HTML as served", skipped)


def cmd_vitals(args) -> int:
    urls = _sample_urls(args)
    lines, problems, skipped = classic.check_vitals(urls)
    for line in lines:
        print(f"     {line}")
    return _report(problems, f"ok: Core Web Vitals good on {len(urls)} sample page(s) (lab)", skipped)


def cmd_profiles(args) -> int:
    site_dir = Path(args.site) if args.site else None
    config = _config_for(args, site_dir)
    sameas = home_sameas(Site(site_dir).pages) if site_dir else None
    if not config["live"]["profiles"]:
        print("no profiles configured (live.profiles in geo.json)")
        return 0
    reports, cross = profiles.check(config, home_sameas=sameas)
    failed = 0
    for r in reports:
        if r.problems:
            failed += 1
            print(f"FAIL {r.id} ({r.url}): {'; '.join(r.problems)}")
        elif not r.checkable:
            print(f"warn {r.id}: not checkable ({r.status}, blocks bots)")
        elif not r.links_back:
            # Names the brand and the domain, but an engine cannot follow it to the site.
            print(f"warn {r.id}: 200, names the brand but never links to the site")
        else:
            print(f"ok   {r.id}: 200, links to the site ({r.follow}, {len(r.rels)} link(s))")
        for n in r.notes:
            print(f"     note: {n}")
    for c in cross:
        print(f"FAIL sameAs: {c}")
    return 1 if failed or cross else 0


def cmd_cohorts(args) -> int:
    print(json.dumps(cohorts(args.csv, args.as_of), indent=2, ensure_ascii=False))
    return 0


def cmd_backlinks(args) -> int:
    from . import backlinks
    config = _config_for(args)
    rivals = {Path(f).stem: backlinks.linking_domains(f) for f in args.rivals}
    if len(rivals) < len(args.rivals):
        raise ValueError("two competitor files have the same name: the name is what tells them apart")
    mine = backlinks.linking_domains(args.own) if args.own else {}
    answers = _answered([r for f in args.panel for r in panel.read_csv(f)]) if args.panel else []
    rows = backlinks.gap(rivals, mine, panel.own_domains_of(config["panel"], config.site_url), answers)
    counts = {**({"you": len(mine)} if args.own else {}), **{k: len(v) for k, v in rivals.items()}}
    print(json.dumps({"linking_domains": counts, "gap": rows}, indent=2, ensure_ascii=False) if args.format == "json"
          else backlinks.format_gap(rows, counts, args.top))
    return 0


def cmd_metrics(args) -> int:
    result = metrics_report(args.csv, args.grain)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _answered(rows: List[dict], also=()) -> List[dict]:
    """The answered rows of a panel series, once each. A missing column is an error, not a zero."""
    rows = panel.unique_observations(rows, lambda m: print(m, file=sys.stderr))
    required = {"date", "engine", "variant", "mentions", "cites", *also}
    if rows and not required <= rows[0].keys():
        raise ValueError(f"missing panel columns: {sorted(required - rows[0].keys())}")
    return panel.answered(rows)


def cmd_panel(args) -> int:
    config = _config_for(args, Path(args.site) if args.site else None)
    cfg = config["panel"]
    if args.action == "template":
        engines = args.engines.split(",") if args.engines else cfg["engines"]
        rows = panel.template(cfg, engines, args.repetitions, args.variants.split(","), _today(args),
                              args.asked.split(",") if args.asked else [""])
        w = csv.DictWriter(sys.stdout, fieldnames=panel.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        return 0
    if not args.csv:
        print("panel summary/urls/gap/cited/fanout/collect/authority/relevance need a CSV file")
        return 2
    if len(args.csv) > 1 and args.action not in ("summary", "urls", "gap", "cited", "fanout"):
        print(f"panel {args.action} reads one CSV")
        return 2
    # Several CSVs are one series (one file per week): the summary spans their dates.
    rows = [r for path in args.csv for r in panel.read_csv(path)]
    args.csv = args.csv[0]
    if args.action == "relevance":
        if not cfg["relevance_terms"]:
            print("Set panel.relevance_terms in geo.json: the words of your category.")
            return 2
        for score, url, hits in panel.relevance(rows, cfg["relevance_terms"]):
            print(f"{score:.2f}  {url}  ({', '.join(hits) or 'no category terms'})")
        return 0
    if args.action == "collect":
        return _panel_collect(args, config, rows)
    if args.action in ("summary", "urls", "gap", "cited", "fanout"):
        rows = _answered(rows, ("prompt_id", "repetition", "sources") if args.action == "urls" else ())
        if not rows:
            print("No answered rows (record mentions or cites as 0 or 1).")
            return 1
        own = panel.own_domains_of(cfg, config.site_url)
        if args.action == "fanout":
            if not args.site:
                print("panel fanout needs --site: it compares the searches with your pages")
                return 2
            print(fanout.format_review(fanout.review(_context(args), rows)))
            return 0
        if args.action == "gap":
            print(panel.format_gap(panel.lost_gap(rows, own)))
            return 0
        if args.action == "cited":
            data = panel.cited_own(rows, own, http.resolve if args.live else None)
            print(panel.format_cited(data))
            return 0
        if args.action == "urls":
            ctx = _context(args) if args.site else None
            checks = run(ctx, ["R9", "R10", "R14"]) if ctx else []
            errors = [r for r in checks if any(i.message.startswith("could not run:") for i in r.issues)]
            if errors:
                raise ValueError(errors[0].issues[0].message)
            data = panel.url_report(rows, cfg, config.site_url, checks, ctx.site if ctx else None)
            print(json.dumps(data, indent=2, ensure_ascii=False))
        else:
            print(panel.format_summary(rows, cfg["own_domains"]))
        return 0
    gap = panel.authority_gap(rows)
    if not gap:
        print("Need rows with role 'own' and 'leader' on the latest date.")
        return 1
    print(f"{gap['date']}: own {gap['own']:g} · median of {gap['leaders']} leaders {gap['median_leaders']:g} · "
          f"lowest leader {gap['min_leaders']:g} · below {gap['below']} of {gap['leaders']}")
    return 0


def _panel_collect(args, config, rows) -> int:
    """Ask Claude the pending claude rows and write the CSV back (or to --out)."""
    cfg = config["panel"]
    names = [config.brand, *cfg.get("aliases", [])]
    if not config.brand:
        print("site.brand is empty: collect needs the brand name to fill mentions")
        return 2
    answers = Path(args.answers or Path(args.csv).with_suffix("").as_posix() + "-answers")
    try:
        result = collect.collect(rows, names, panel.own_domains_of(cfg, config.site_url), answers,
                                 model=args.model, max_usd=args.max_usd,
                                 suffix=cfg.get("collect_suffix", collect.DEFAULT_SUFFIX), limit=args.limit,
                                 jobs=args.jobs)
    except (RuntimeError, FileNotFoundError) as e:
        print(e)
        return 2
    if not result["asked"]:
        print("asked 0, saved 0: no claude row with mentions and cites blank; nothing written")
        return 0
    out = Path(args.out or args.csv)
    fields = list(dict.fromkeys([*panel.COLUMNS, *(rows[0].keys() if rows else [])]))
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"asked {result['asked']}, saved {result['saved']}, USD {result['usd']:.2f}; answers in {answers}; wrote {out}")
    for failure in result["failed"]:
        print(f"FAIL {failure}")
    return 1 if result["failed"] else 0


def cmd_refresh(args) -> int:
    site_dir = Path(args.site)
    config = _config_for(args, site_dir)
    settings = config["refreshes"]
    log = RefreshLog(config.path(settings["log"]), Site(site_dir), settings, _today(args))
    try:
        return _refresh_action(args, config, log)
    except (KeyError, ValueError) as e:
        print(str(e).strip("'\""))
        return 1


def _refresh_action(args, config, log: RefreshLog) -> int:
    pages = [_norm(p) for p in args.pages]
    if args.action == "register":
        ev = log.register(pages[0], args.what or "", read_export(args.baseline, config.site_url), args.controls)
        print(f"registered {ev['page']} ({ev['words_before']} words). Frozen controls: {', '.join(ev['controls'])}")
    elif args.action == "close":
        ev = log.close(pages[0])
        print(f"{ev['page']}: {ev['words_after']} words ({ev['change']:.0%} change) -> {ev['kind']}")
    elif args.action == "check":
        frozen = log.frozen()
        hits = [f"{p}: {frozen[p]}" for p in pages if p in frozen]
        print("\n".join(hits) or "free")
        return 1 if hits else 0
    elif args.action == "measure":
        before, after = read_export(args.before, config.site_url), read_export(args.after, config.site_url)
        print("\n".join(log.measure(before, after)) or "no refreshes registered")
    else:
        for r in log.refreshes().values():
            print(f"{r['date']} {r['page']} '{r['what']}' {r.get('kind', 'open')} · controls: {', '.join(r['controls'])}")
    return 0


# --- parser ---------------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="geo_harness", description="Keep a static site citable by AI search.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    def with_config(p):
        p.add_argument("--config", help="path to geo.json (default: next to the site, its parent, or ./geo.json)")
        return p

    p = with_config(sub.add_parser("check", help="run every offline rule; exit 1 if anything blocks"))
    p.add_argument("site")
    p.add_argument("--only", help="comma-separated rule ids, e.g. R1,R9,G3")
    p.add_argument("--new", nargs="*", metavar="PATH", help="pages about to be published: R13, T1 and T2 judge only these, and R13 and T2 block")
    p.add_argument("--format", choices=("text", "md", "json"), default="text")
    p.add_argument("--md", metavar="FILE", help="also write the dashboard as Markdown")
    p.add_argument("--today", help="pin the date (YYYY-MM-DD)")
    p.add_argument("--show-off", action="store_true", help="list rules that are off")
    p.set_defaults(func=cmd_check)

    p = with_config(sub.add_parser("inventory", help="print the indexable paths (save it after a good publish, for G3)"))
    p.add_argument("site")
    p.add_argument("--entity", help="instead, list the guides (planned ones too) that name this product")
    p.set_defaults(func=cmd_inventory)

    p = with_config(sub.add_parser("rules", help="list rules and their configured level"))
    p.set_defaults(func=cmd_rules)

    p = with_config(sub.add_parser("bots", help="live: can AI search bots read the sample pages?"))
    p.add_argument("--robots-only", action="store_true")
    p.set_defaults(func=cmd_bots)

    p = with_config(sub.add_parser("headers", help="live: security headers of the sample pages"))
    p.set_defaults(func=cmd_headers)

    p = with_config(sub.add_parser("render", help="live: is the text in the HTML as served, without JavaScript? (Chrome)"))
    p.set_defaults(func=cmd_render)

    p = with_config(sub.add_parser("vitals", help="live: Core Web Vitals of the sample pages, mobile and desktop (Lighthouse)"))
    p.set_defaults(func=cmd_vitals)

    p = with_config(sub.add_parser("profiles", help="live: external profiles name the brand and link back"))
    p.add_argument("site", nargs="?", help="site directory, to cross-check the home page sameAs")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("cohorts", help="compare publication weeks at 14 and 28 days")
    p.add_argument("csv")
    p.add_argument("--as-of", type=datetime.date.fromisoformat, required=True, help="YYYY-MM-DD")
    p.set_defaults(func=cmd_cohorts)

    p = sub.add_parser("metrics", help="validate one search export and print JSON")
    p.add_argument("grain", choices=("pages", "daily", "bing-ai", "google-ai"))
    p.add_argument("csv")
    p.set_defaults(func=cmd_metrics)

    p = with_config(sub.add_parser("backlinks", help="sites that link to competitors and not to you, from link exports"))
    p.add_argument("rivals", nargs="+", metavar="RIVAL.csv", help="one link export per competitor, named after it")
    p.add_argument("--own", metavar="CSV", help="the same export for your site, to leave out who already links")
    p.add_argument("--panel", nargs="+", default=[], metavar="CSV", help="panel CSVs: sites AI answers cite go first")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.set_defaults(func=cmd_backlinks)

    p = with_config(sub.add_parser("panel", help="AI answer panel: template, summary, urls, gap, cited, fanout, collect, authority, relevance"))
    p.add_argument("--site", help="urls and fanout: compare with the pages of the local build")
    p.add_argument("action", choices=("template", "summary", "urls", "gap", "cited", "fanout", "collect", "authority", "relevance"))
    p.add_argument("csv", nargs="*", help="one CSV, or several of one series for summary, urls, gap, cited and fanout")
    p.add_argument("--engines")
    p.add_argument("--repetitions", type=int, default=panel.MIN_ASKED)
    p.add_argument("--asked", help="template: sources, plain or sources,plain (with or without asking for the pages used)")
    p.add_argument("--variants", default="base,brand")
    p.add_argument("--today")
    p.add_argument("--live", action="store_true", help="cited: fetch each own URL to see if it redirects or fails")
    p.add_argument("--model", default="sonnet", help="collect: Claude model")
    p.add_argument("--max-usd", type=float, default=0.5, help="collect: budget per answer")
    p.add_argument("--limit", type=int, help="collect: ask at most this many rows")
    p.add_argument("--jobs", type=int, default=4, help="collect: answers asked at the same time")
    p.add_argument("--answers", help="collect: folder for the answers (default: <csv>-answers)")
    p.add_argument("--out", help="collect: write the filled CSV here instead of over the input")
    p.set_defaults(func=cmd_panel)

    p = with_config(sub.add_parser("queries", help="Search Console queries near page one and their guide's title"))
    p.add_argument("site")
    p.add_argument("export", help="Queries.csv or the zip Search Console exports")
    p.add_argument("--near", type=int, default=15, help="position from which a better title can help")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.set_defaults(func=cmd_queries)

    p = with_config(sub.add_parser("links", help="sentences that could link to the guides near page one"))
    p.add_argument("site")
    p.add_argument("export", help="Pages.csv or the zip Search Console exports")
    p.add_argument("--near", type=int, default=20, help="last position that counts as near page one")
    p.add_argument("--top", type=int, default=10, help="how many guides to print")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--today", help="pin the date (YYYY-MM-DD)")
    p.set_defaults(func=cmd_links)

    p = with_config(sub.add_parser("plan", help="the few moves worth doing next, and whether the last ones worked"))
    p.add_argument("site")
    p.add_argument("csv", nargs="*", help="every panel CSV of the series, old and new")
    p.add_argument("--queries", metavar="EXPORT", help="Queries.csv or the zip Search Console exports")
    p.add_argument("--previous", nargs="+", default=[], metavar="PLAN", help="saved plans, to see what became of their moves")
    p.add_argument("--save", metavar="FILE", help="write the plan as JSON, for a person to approve")
    p.add_argument("--top", type=int, default=5, help="how many moves to propose")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--today", help="pin the date (YYYY-MM-DD)")
    p.set_defaults(func=cmd_plan)

    p = with_config(sub.add_parser("refresh", help="refreshes measured against a control group"))
    p.add_argument("action", choices=("register", "close", "check", "measure", "list"))
    p.add_argument("site")
    p.add_argument("pages", nargs="*")
    p.add_argument("--what", help="register: what will change")
    p.add_argument("--baseline", help="register: CSV export to pick controls by impressions")
    p.add_argument("--controls", type=int, default=2)
    p.add_argument("--before")
    p.add_argument("--after")
    p.add_argument("--today")
    p.set_defaults(func=cmd_refresh)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, FileNotFoundError, ValueError, csv.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
