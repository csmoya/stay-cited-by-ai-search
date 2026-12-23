"""Fill the panel's Claude rows by asking Claude itself, one clean run per answer.

A subagent of your own session is not a buyer: it reads your project files, your memory and your connectors, and
any of them may name your brand. So each answer is its own `claude -p` run, started in an empty temporary folder,
with web search and web fetch as its only tools, in safe mode (no CLAUDE.md, skills, plugins, hooks or MCP
servers), no user settings and no saved session. As a second guard it refuses to start when a CLAUDE.md sits in a
folder above the temporary one.

Only rows whose engine is `claude` and whose mentions and cites are both blank are asked. The answer is saved word
for word; sources, mentions and cites are filled from it, and `notes` says they were filled automatically. The run's
events fill what the engine did before answering: whether it searched, its queries and the URLs it got back.
lost_reason, accuracy and wrong_claim stay for a person: telling a recommendation from a warning needs reading.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple

from .panel import domain

URL = re.compile(r"https?://[^\s<>\"'`\]]+")
DEFAULT_SUFFIX = "\n\nList the URLs of the pages you used."
_RESULT_URL = re.compile(r'"url"\s*:\s*"(https?://[^"\\]+)"')
Runner = Callable[[List[str], str], subprocess.CompletedProcess]


def _run(cmd: List[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600)


def claude_md_above(folder: Path) -> Optional[Path]:
    """A CLAUDE.md in the folder or any parent: Claude Code would load it into every run."""
    for d in [folder, *folder.parents]:
        f = d / "CLAUDE.md"
        if f.is_file():
            return f
    return None


def urls_in(text: str) -> List[str]:
    """URLs in an answer, in order, without trailing punctuation, tracking tags or repeats."""
    out = []
    for m in URL.finditer(text):
        u = m.group(0).rstrip(".,;:!?*")
        while u.endswith(")") and u.count(")") > u.count("("):  # "(see https://x/y)" but not wiki/Note_(typography)
            u = u[:-1].rstrip(".,;:!?*")
        u = re.sub(r"([?&])utm_[a-z]+=[^&#]*&?", r"\1", u).rstrip("?&")
        if u not in out:
            out.append(u)
    return out


def names_brand(text: str, names: Iterable[str]) -> bool:
    """Whether the answer says one of the brand's names as a whole word, any case."""
    return any(n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.I) for n in names)


def _texts(content) -> List[str]:
    """The text of a tool result, which is a string or a list of blocks."""
    if isinstance(content, str):
        return [content]
    return [b["text"] for b in content or [] if isinstance(b, dict) and isinstance(b.get("text"), str)]


def read_run(stdout: str) -> dict:
    """The final result of a run, with `queries` and `retrieved` (URLs its searches returned or it opened) when the
    output has events. They are None when it does not: one JSON object says nothing about searches. Events are
    counted because `usage.server_tool_use` said 0 on runs that did search."""
    events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    if not all(isinstance(e, dict) for e in events):
        raise ValueError("not a list of events")
    results = [e for e in events if e.get("type") == "result"] or (events if len(events) == 1 else [])
    if not results:
        raise ValueError("no result")
    out = dict(results[-1], queries=None, retrieved=None)
    if not any(e.get("type") == "assistant" for e in events):
        return out
    queries, retrieved, searches = [], [], set()
    for e in events:
        message = e.get("message")
        blocks = message.get("content") if isinstance(message, dict) else None
        for b in blocks if isinstance(blocks, list) else []:
            tool, given = b.get("name"), b.get("input") or {}
            if b.get("type") == "tool_use" and tool == "WebSearch" and given.get("query"):
                queries.append(" ".join(given["query"].replace(";", ",").split()))
                searches.add(b.get("id"))
            elif b.get("type") == "tool_use" and tool == "WebFetch" and given.get("url"):
                retrieved.append(given["url"])
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in searches:
                for text in _texts(b.get("content")):
                    retrieved += _RESULT_URL.findall(text)
    out.update(queries=list(dict.fromkeys(queries)), retrieved=list(dict.fromkeys(retrieved)))
    return out


def command(model: str, max_usd: float) -> List[str]:
    # --safe-mode: no CLAUDE.md (user or project), skills, plugins, hooks or MCP servers; sign-in still works.
    return ["claude", "-p", "--safe-mode", "--output-format", "stream-json", "--verbose", "--model", model,
            "--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch", "--strict-mcp-config", "--setting-sources", "project",
            "--no-session-persistence", "--max-budget-usd", str(max_usd)]


def collect(rows: List[dict], brand_names: Iterable[str], own: Iterable[str], answers_dir: Path,
            model: str = "sonnet", max_usd: float = 0.5, suffix: str = DEFAULT_SUFFIX, limit: Optional[int] = None,
            run: Runner = _run, workdir: Optional[Path] = None, jobs: int = 1) -> dict:
    """Ask every pending Claude row, `jobs` at a time. Changes `rows` in place and returns what was spent and what
    failed. Each answer takes about a minute, so a panel of 30 questions goes from half an hour to a few minutes."""
    names = [n for n in brand_names if n]
    own = {domain(d) for d in own}
    pending = [r for r in rows if r.get("engine", "").lower() == "claude" and not r.get("mentions") and not r.get("cites")]
    if limit is not None:
        pending = pending[:limit]
    report = {"asked": len(pending), "saved": 0, "failed": [], "usd": 0.0}
    if not pending:
        return report
    with tempfile.TemporaryDirectory(prefix="stay-cited-", dir=workdir) as tmp:
        found = claude_md_above(Path(tmp).resolve())
        if found:
            raise RuntimeError(f"{found} would be read by every run: run from a temporary folder outside it "
                               "(TMPDIR) or move the file")
        answers_dir.mkdir(parents=True, exist_ok=True)

        def ask(r: dict) -> Tuple[float, Optional[str]]:
            """(cost, failure). Fills the row on success; every run reads the same empty folder."""
            key = "-".join(r.get(k, "") or "x" for k in ("date", "prompt_id", "variant", "repetition"))
            asked = "plain" if r.get("asked") == "plain" or not suffix.strip() else "sources"
            if asked == "plain":
                key += "-plain"
            try:
                proc = run(command(model, max_usd) + [r["prompt"] + (suffix if asked == "sources" else "")], tmp)
            except subprocess.TimeoutExpired:
                return 0.0, f"{key}: no answer in 10 minutes"
            try:
                out = read_run(proc.stdout)
            except ValueError:
                return 0.0, f"{key}: no JSON from claude ({(proc.stderr or '').strip()[:120]})"
            cost = float(out.get("total_cost_usd") or 0)
            text = out.get("result") or ""
            if out.get("is_error") or not text.strip():
                return cost, f"{key}: {out.get('subtype') or 'empty answer'}"
            path = answers_dir / f"{key}.md"
            path.write_text(text, encoding="utf-8")
            urls = urls_in(text)
            r["sources"] = ";".join(urls)
            r["asked"] = asked
            if out["queries"] is not None:
                r["searched"] = "1" if out["queries"] or out["retrieved"] else "0"
                r["queries"], r["retrieved"] = ";".join(out["queries"]), ";".join(out["retrieved"])
            r["cites"] = "1" if any(domain(u) == o or domain(u).endswith("." + o) for u in urls for o in own) else "0"
            if names_brand(r["prompt"], names):
                # The question names the brand, so the answer repeats it even when it says it found nothing
                # ("I couldn't find anything called X"). Only a reader can tell.
                r["mentions"] = ""
                note = f"auto: claude {model}, answer in {path.name}; the prompt names the brand: read it for mentions"
            else:
                r["mentions"] = "1" if names_brand(text, names) else "0"
                note = f"auto: claude {model}, answer in {path.name}; check mentions"
            r["notes"] = f"{r['notes']} · {note}" if r.get("notes") else note
            return cost, None

        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            for cost, failure in pool.map(ask, pending):  # map keeps the CSV order in the report
                report["usd"] += cost
                if failure:
                    report["failed"].append(failure)
                else:
                    report["saved"] += 1
    return report
