#!/usr/bin/env python3
"""Kibo vault MCP server: the only door the agent has to the vault.

Wraps the scripts in tools/ and enforces AGENTS.md in code (see vault_guard.py):
- privado/ is invisible; raw/ is read-only; no web tools exist here.
- Wiki pages stay draft; proposals stay pending; preferences/profile are protected.

Run (stdio):  kibo tool mcp_server
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from vault_guard import (  # noqa: E402
    MAX_READ_CHARS, GuardError, check_append, check_proposal_write, check_read, check_wiki_write, resolve,
)
from vaultlib import VAULT, find_secret, now, today_str  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parent


class ToolFailure(ToolError):
    """Reported to the agent as a failed tool call (isError), never as a success."""
LISTABLE = ("wiki", "raw/inbox", "raw/dictations", "raw/clips", "raw/research", "raw/chats", "diario", "propuestas")

server = MCPServer(
    name="kibo-vault",
    instructions="Tools over the owner's Kibo vault. privado/ does not exist for you. raw/ is read-only.",
    log_level="CRITICAL",  # refused actions are expected; they go back to the agent, not to the terminal
)


def _run(script: str, *args: str) -> str:
    proc = subprocess.run([sys.executable, str(TOOLS_DIR / script), *args],
                          cwd=VAULT, capture_output=True, text=True, timeout=60)
    out = (proc.stdout or "").strip()
    if proc.returncode != 0:
        raise ToolFailure((proc.stderr or out or f"{script} failed").strip())
    return out


@server.tool()
def search(query: str, scope: str = "default", limit: int = 8) -> str:
    """Exact-word search in the vault. scope: default|wiki|raw|diario|propuestas|sistema|all. Returns JSON."""
    args = [query, "--json", "--limit", str(max(1, min(limit, 20)))]
    if scope != "default":
        args += ["--in", scope]
    return _run("search.py", *args)


@server.tool()
def semantic_search(query: str, limit: int = 4) -> str:
    """Search the vault by meaning. Returns JSON chunks: file, heading, score, text."""
    import index  # lazy: loads the embedding model only when needed
    index.build()  # incremental, only re-embeds changed notes
    return json.dumps(index.query(query, max(1, min(limit, 12))), ensure_ascii=False)


@server.tool()
def read_note(path: str) -> str:
    """Read a note by path, e.g. wiki/projects/kibo.md."""
    try:
        text = check_read(path).read_text(encoding="utf-8")
    except GuardError as exc:
        # an answer, not an error: four errors in a row aborted the whole reply (2026-12-06, «/prueba1»)
        return (f"No se puede leer «{path}»: {exc}. No la pidas otra vez; usa list_notes o search para encontrar "
                "la ruta, o responde con lo que ya tienes.")
    if len(text) > MAX_READ_CHARS:
        text = text[:MAX_READ_CHARS] + f"\n\n[truncated at {MAX_READ_CHARS} chars]"
    return text


@server.tool()
def list_notes(folder: str = "wiki") -> str:
    """List notes in: wiki (or subfolder), raw, raw/inbox|dictations|clips|research, diario, propuestas."""
    folder = folder.strip().strip("/") or "wiki"
    roots = [r for r in LISTABLE if r.startswith("raw/")] if folder == "raw" else [folder]
    if not all(any(r == x or r.startswith(x + "/") for x in LISTABLE) for r in roots):
        raise ToolFailure(f"folder must be one of: wiki, raw, {', '.join(LISTABLE[1:])}")
    files = []
    for r in roots:
        try:
            base = resolve(r + "/x.md")[0].parent
        except GuardError as exc:
            raise ToolFailure(str(exc)) from exc
        if base.is_dir():
            files += sorted(p.relative_to(VAULT).as_posix() for p in base.rglob("*.md"))
    return "\n".join(files) or "(empty)"


@server.tool()
def status() -> str:
    """Vault status JSON: pending sources, proposals, learning queue, today's actions."""
    return _run("status.py", "--json")


@server.tool()
def new_proposal(title: str, kind: str) -> str:
    """Create an empty proposal. kind: research|skill|preference|system. Returns its path."""
    return _run("new_note.py", "proposal", title, "--kind", kind)


@server.tool()
def write_wiki(path: str, content: str) -> str:
    """Create a wiki page: path wiki/<people|projects|concepts|syntheses>/<slug>.md; content = full Markdown
    with frontmatter (type, status: draft, confidence, sources: ["[[raw/...]]"], created, updated, tags).
    Existing pages cannot lose content: use append_line to add."""
    try:
        target = check_wiki_write(path, content)
    except GuardError as exc:
        raise ToolFailure(str(exc)) from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
    return f"written: {target.relative_to(VAULT).as_posix()}"


@server.tool()
def append_line(path: str, section: str, line: str) -> str:
    """Add one line under '## section' of an existing wiki page (e.g. _index.md 'Concepts',
    learning-queue.md 'Queue')."""
    try:
        target, line = check_append(path, line)
    except GuardError as exc:
        raise ToolFailure(str(exc)) from exc
    lines = target.read_text(encoding="utf-8").splitlines()
    head = f"## {section.strip().lstrip('#').strip()}"
    idx = next((i for i, l in enumerate(lines) if l.strip().lower() == head.lower()), None)
    if idx is None:
        lines += ["", head, line]
    else:
        end = next((j for j in range(idx + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
        while end > idx + 1 and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"appended to {target.relative_to(VAULT).as_posix()} under {head}"


@server.tool()
def write_proposal(path: str, content: str) -> str:
    """Fill a pending proposal (full Markdown, keep kind and status: pending)."""
    try:
        target = check_proposal_write(path, content)
    except GuardError as exc:
        raise ToolFailure(str(exc)) from exc
    target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
    return f"written: {target.relative_to(VAULT).as_posix()}"


@server.tool()
def append_kibo_log(text: str) -> str:
    """Add one line to today's diary under '## Kibo log'."""
    text = " ".join(text.split())
    if not text:
        raise ToolFailure("empty text")
    if find_secret(text):
        raise ToolFailure("text looks like a secret; not written")
    day = today_str()
    note = VAULT / "diario" / f"{day}.md"
    if not note.exists():
        tpl = (VAULT / "sistema/templates/daily.md").read_text(encoding="utf-8")
        note.write_text(tpl.replace("{{date:YYYY-MM-DD}}", day), encoding="utf-8")
    body = note.read_text(encoding="utf-8")
    if "## Kibo log" not in body:
        body = body.rstrip("\n") + "\n\n## Kibo log\n"
    line = f"- {now().strftime('%H:%M')} {text}"
    note.write_text(body.rstrip("\n") + "\n" + line + "\n", encoding="utf-8")
    return f"appended to diario/{day}.md"


@server.tool()
def log_action(request: str, action: str, tools: str = "", outcome: str = "ok",
               delegated_to: str = "", proposal: str = "") -> str:
    """Log what you did. outcome: ok|partial|failed."""
    args = ["add", "--request", request, "--action", action, "--outcome", outcome]
    for flag, value in (("--tools", tools), ("--delegated-to", delegated_to), ("--proposal", proposal)):
        if value:
            args += [flag, value]
    try:
        return "logged " + _run("log_action.py", *args)
    except GuardError as exc:
        raise ToolFailure(str(exc)) from exc


if __name__ == "__main__":
    server.run("stdio")
