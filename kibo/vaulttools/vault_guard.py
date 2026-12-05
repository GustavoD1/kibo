"""Path and content guards for agent-facing vault tools. Standard library only.

These checks enforce AGENTS.md in code, so a small local model cannot break the
rules by mistake. Every agent read or write goes through `check_read` / `check_write`.
"""

from __future__ import annotations

import re
from pathlib import Path

from vaultlib import VAULT, find_secret, parse_frontmatter

# Readable by the agent (AGENTS.md section 6, level A). privado/ is never listed.
READ_ROOTS = ("wiki", "raw/inbox", "raw/dictations", "raw/clips", "raw/research", "raw/chats",
              "diario", "propuestas", "sistema", "AGENTS.md")
# Writable by the agent with write_wiki / write_proposal.
WIKI_ROOT = "wiki"
PROPOSAL_ROOT = "propuestas"
# Level B: wiki pages the agent may not edit directly (needs a preference proposal).
PROTECTED_WIKI = {"wiki/preferences.md", "wiki/profile.md"}
WIKI_FOLDERS = ("wiki/people/", "wiki/projects/", "wiki/concepts/", "wiki/syntheses/")
WIKI_TOP_FILES = {"wiki/_index.md", "wiki/learning-queue.md"}
FORBIDDEN_PARTS = {"privado", ".git", ".obsidian", ".trash", ".venv"}
MAX_READ_CHARS = 12_000
VALID_STATUS = {"draft", "stale"}  # the agent never sets "reviewed"
PROPOSAL_STATUS = {"pending"}       # only the owner approves


class GuardError(ValueError):
    """Raised when an agent action breaks a vault rule."""


def resolve(rel: str) -> tuple[Path, str]:
    """Resolve a vault-relative path; reject escapes, symlink tricks and forbidden folders."""
    if not rel or "\x00" in rel:
        raise GuardError("empty or invalid path")
    rel = rel.strip().lstrip("/")
    if not rel.endswith(".md") and rel != "AGENTS.md":
        rel_md = rel + ".md"
    else:
        rel_md = rel
    path = (VAULT / rel_md).resolve()
    try:
        norm_rel = path.relative_to(VAULT).as_posix()
    except ValueError as exc:
        raise GuardError("path is outside the vault") from exc
    if any(part in FORBIDDEN_PARTS for part in Path(norm_rel).parts):
        raise GuardError("forbidden folder")
    return path, norm_rel


def _under(norm_rel: str, root: str) -> bool:
    return norm_rel == root or norm_rel.startswith(root + "/")


def check_read(rel: str) -> Path:
    path, norm_rel = resolve(rel)
    if not any(_under(norm_rel, r) for r in READ_ROOTS):
        raise GuardError(f"not readable by the agent: {norm_rel}")
    if not path.is_file():
        raise GuardError(f"not found: {norm_rel}")
    return path


def _check_content(content: str) -> dict:
    secret = find_secret(content)
    if secret:
        raise GuardError(f"content looks like a secret ({secret}); not written")
    fm = parse_frontmatter(content)
    if fm is None:
        raise GuardError("missing frontmatter (see AGENTS.md section 4)")
    return fm


def check_wiki_write(rel: str, content: str) -> Path:
    rel = rel.strip().lstrip("/")
    if rel.split("/", 1)[0] in ("people", "projects", "concepts", "syntheses"):
        rel = "wiki/" + rel  # small models often drop the wiki/ prefix
    path, norm_rel = resolve(rel)
    if not _under(norm_rel, WIKI_ROOT):
        raise GuardError("write_wiki only writes inside wiki/, e.g. wiki/concepts/my-topic.md")
    if norm_rel in PROTECTED_WIKI:
        raise GuardError(f"{norm_rel} needs a preference proposal (level B)")
    if not (norm_rel.startswith(WIKI_FOLDERS) or norm_rel in WIKI_TOP_FILES):
        raise GuardError("wiki pages go in wiki/people|projects|concepts|syntheses/ "
                         "(daily notes: use append_kibo_log)")
    fm = _check_content(content)
    if str(fm.get("status", "")).strip() not in VALID_STATUS:
        raise GuardError("status must be draft or stale; only the owner sets reviewed")
    if norm_rel not in WIKI_TOP_FILES and not fm.get("sources"):
        raise GuardError("frontmatter needs a non-empty sources list (cite what you read)")
    if not re.fullmatch(r"[a-z0-9/_-]+\.md", norm_rel):
        raise GuardError("file name must be a lowercase kebab-case slug")
    if norm_rel in WIKI_TOP_FILES:
        raise GuardError(f"{norm_rel} is append-only: use append_line")
    body = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", content, flags=re.DOTALL)
    check_links(body)  # sources may cite raw files; body links must resolve
    if path.exists():
        check_no_loss(path.read_text(encoding="utf-8"), content)
    return path


LINK_RE = re.compile(r"\[\[([^\[\]|#]+)(?:[|#][^\[\]]*)?\]\]")


def check_links(text: str) -> None:
    """Refuse text with [[links]] to notes that do not exist (models mistype paths)."""
    bad = []
    for target in {m.group(1).strip() for m in LINK_RE.finditer(text)}:
        t = target.removesuffix(".md")
        if (VAULT / f"{t}.md").is_file() or (VAULT / t).is_file():
            continue  # full vault-relative path
        if "/" not in t and any("privado" not in p.parts for p in VAULT.rglob(f"{t}.md")):
            continue  # bare note name, Obsidian style
        bad.append(target)  # partial paths like concepts/x are broken for lint and Obsidian
    if bad:
        raise GuardError(f"links to notes that do not exist: {sorted(bad)}; fix the paths")


HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)


def check_no_loss(old: str, new: str) -> None:
    """Edits must keep existing knowledge: no dropped headings, no big shrink. Small models
    tend to rewrite whole pages from memory and silently lose content."""
    lost = {h.lower() for h in HEADING_RE.findall(old)} - {h.lower() for h in HEADING_RE.findall(new)}
    if lost:
        raise GuardError(f"edit would remove sections {sorted(lost)}; keep all existing content and add to it "
                         "(read_note first, or use append_line)")
    if len(new) < 0.8 * len(old):
        raise GuardError("edit would delete more than 20% of the page; keep existing content (use append_line)")


def check_append(rel: str, line: str) -> tuple[Path, str]:
    rel = rel.strip().lstrip("/")
    path, norm_rel = resolve(rel)
    if not _under(norm_rel, WIKI_ROOT) or norm_rel in PROTECTED_WIKI:
        raise GuardError("append_line only edits wiki/ pages (not preferences/profile)")
    if not path.is_file():
        raise GuardError(f"not found: {norm_rel} (create it with write_wiki)")
    line = " ".join(line.split())
    if not line:
        raise GuardError("empty line")
    if find_secret(line):
        raise GuardError("line looks like a secret; not written")
    check_links(line)
    return path, line


def check_proposal_write(rel: str, content: str) -> Path:
    path, norm_rel = resolve(rel)
    if not _under(norm_rel, PROPOSAL_ROOT) or norm_rel.endswith("_README.md"):
        raise GuardError("write_proposal only writes proposal files in propuestas/")
    fm = _check_content(content)
    if str(fm.get("kind", "")).strip() not in {"research", "skill", "preference", "system"}:
        raise GuardError("proposal frontmatter needs kind: research|skill|preference|system (keep the template's)")
    if str(fm.get("status", "")).strip() not in PROPOSAL_STATUS:
        raise GuardError("the agent can only leave proposals as pending; the owner approves")
    try:
        check_links(re.sub(r"\A---\s*\n.*?\n---\s*\n", "", content, flags=re.DOTALL))
    except GuardError as exc:
        raise GuardError(f"{exc}. Pages that do not exist yet go in backticks, e.g. `wiki/concepts/x.md`") from exc
    if path.exists():
        old = parse_frontmatter(path.read_text(encoding="utf-8")) or {}
        if str(old.get("status", "")).strip() != "pending":
            raise GuardError("only pending proposals can be edited by the agent")
    return path
