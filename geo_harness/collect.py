"""Fill the panel's Claude rows by asking Claude itself, one clean run per answer.

A subagent of your own session is not a buyer: it reads your project files, your memory and your connectors, and
any of them may name your brand. So each answer is its own `claude -p` run, started in an empty temporary folder,
with web search and web fetch as its only tools, in safe mode (no CLAUDE.md, skills, plugins, hooks or MCP
servers), no user settings and no saved session. As a second guard it refuses to start when a CLAUDE.md sits in a
folder above the temporary one.

Only rows whose engine is `claude` and whose mentions and cites are both blank are asked. The answer is saved word
for word; sources, mentions and cites are filled from it, and `notes` says they were filled automatically.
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


def command(model: str, max_usd: float) -> List[str]:
    # --safe-mode: no CLAUDE.md (user or project), skills, plugins, hooks or MCP servers; sign-in still works.
    return ["claude", "-p", "--safe-mode", "--output-format", "json", "--model", model, "--tools", "WebSearch,WebFetch",
            "--allowedTools", "WebSearch,WebFetch", "--strict-mcp-config", "--setting-sources", "project",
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
            try:
                proc = run(command(model, max_usd) + [r["prompt"] + suffix], tmp)
            except subprocess.TimeoutExpired:
                return 0.0, f"{key}: no answer in 10 minutes"
            try:
                out = json.loads(proc.stdout)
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
