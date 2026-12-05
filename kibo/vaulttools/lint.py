#!/usr/bin/env python3
"""Vault lint for the Kibo vault. Standard library only.

Checks:
  - broken [[wikilinks]] (aliases, headings and block refs are handled)
  - missing or malformed frontmatter in wiki/ pages and propuestas/
  - unprocessed raw sources (no wiki page cites them)
  - orphan wiki pages (nothing links to them)
  - stale pages (updated more than N days ago)
  - secrets that look like API keys or passwords

Usage:
    kibo tool lint [--vault PATH] [--stale-days 90] [--json]

The agent reads the report; it does not re-implement these checks itself.
Never scans the `privado/` folder.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

EXCLUDED_DIRS = {"privado", ".obsidian", ".git", ".trash", "__pycache__", "tools", ".kibo", ".venv"}
RAW_SOURCE_DIRS = ("raw/inbox", "raw/dictations", "raw/clips", "raw/research", "raw/chats")

WIKILINK_RE = re.compile(r"\[\[([^\[\]]+?)\]\]")
FENCED_CODE_RE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1", re.DOTALL | re.MULTILINE)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(\n|\Z)", re.DOTALL)
REQUIRED_KEYS = ("type", "status", "sources")
VALID_STATUS = {"draft", "reviewed", "stale", "active"}
PROPOSAL_STATUS = {"pending", "approved", "rejected", "applied"}
PROPOSAL_KINDS = {"research", "skill", "preference", "system", "plan"}

SECRET_PATTERNS = [
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "possible API key"),  # sk-, sk-proj-, sk-ant-
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"), "possible GitHub token"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*\S{8,}"),
     "possible credential assignment"),
]


def norm(text: str) -> str:
    """NFC-normalize so macOS filenames compare correctly."""
    return unicodedata.normalize("NFC", text)


def is_excluded(path: Path, vault: Path) -> bool:
    return any(part in EXCLUDED_DIRS for part in path.relative_to(vault).parts)


def md_files(vault: Path) -> list[Path]:
    return sorted(p for p in vault.rglob("*.md") if not is_excluded(p, vault))


def parse_frontmatter(text: str) -> dict | None:
    """Minimal YAML reader: flat `key: value` pairs and simple inline lists."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None
    data: dict[str, object] = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key.strip()] = [v.strip() for v in inner.split(",") if v.strip()]
        else:
            data[key.strip()] = value
    return data


def strip_code(text: str) -> str:
    """Blank out fenced and inline code so examples are not linted as links."""
    text = FENCED_CODE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return INLINE_CODE_RE.sub(" ", text)


def link_target(raw: str) -> str:
    """Strip alias, heading and block-ref parts from a wikilink."""
    target = raw.split("|", 1)[0]
    target = target.split("#", 1)[0]
    return norm(target.strip())


def build_index(vault: Path, files: list[Path]) -> dict[str, Path]:
    """Map every resolvable name (stem and relative path, with and without .md)."""
    index: dict[str, Path] = {}
    for path in files:
        rel = norm(str(path.relative_to(vault)))
        for key in (norm(path.stem), norm(path.name), rel, rel[:-3]):
            index.setdefault(key, path)
    # Non-markdown attachments can also be link targets.
    for path in vault.rglob("*"):
        if path.is_file() and path.suffix != ".md" and not is_excluded(path, vault):
            rel = norm(str(path.relative_to(vault)))
            for key in (norm(path.name), rel):
                index.setdefault(key, path)
    return index


def compute_report(vault: Path, stale_days: int = 90) -> tuple[dict[str, list], int]:
    """Run every check. Returns (report, number of markdown files scanned)."""
    files = md_files(vault)
    index = build_index(vault, files)

    report: dict[str, list] = {
        "broken_links": [],
        "frontmatter": [],
        "unprocessed_sources": [],
        "orphans": [],
        "stale": [],
        "secrets": [],
    }

    linked_to: set[Path] = set()
    cited_sources: set[str] = set()
    today = date.today()

    for path in files:
        rel = str(path.relative_to(vault))
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            report["frontmatter"].append({"file": rel, "problem": f"unreadable: {exc}"})
            continue

        prose = strip_code(text)
        for raw_link in WIKILINK_RE.findall(prose):
            target = link_target(raw_link)
            if not target:
                continue
            hit = index.get(target)
            if hit is None:
                report["broken_links"].append({"file": rel, "link": target})
            else:
                linked_to.add(hit)

        for pattern, label in SECRET_PATTERNS:
            if pattern.search(text):
                report["secrets"].append({"file": rel, "problem": label})
                break

        in_wiki = rel.startswith("wiki/")
        fm = parse_frontmatter(text)

        if in_wiki and not path.name.startswith("_"):
            if fm is None:
                report["frontmatter"].append({"file": rel, "problem": "no frontmatter"})
            else:
                for key in REQUIRED_KEYS:
                    if key not in fm:
                        report["frontmatter"].append(
                            {"file": rel, "problem": f"missing key: {key}"}
                        )
                status = fm.get("status")
                if isinstance(status, str) and status not in VALID_STATUS:
                    report["frontmatter"].append(
                        {"file": rel, "problem": f"invalid status: {status}"}
                    )
                updated = fm.get("updated")
                if isinstance(updated, str) and updated:
                    try:
                        when = datetime.strptime(updated, "%Y-%m-%d").date()
                        age = (today - when).days
                        if age > stale_days:
                            report["stale"].append({"file": rel, "days": age})
                    except ValueError:
                        report["frontmatter"].append(
                            {"file": rel, "problem": f"invalid updated date: {updated}"}
                        )

        if rel.startswith("propuestas/") and not path.name.startswith("_"):
            if fm is None:
                report["frontmatter"].append({"file": rel, "problem": "no frontmatter"})
            else:
                if fm.get("status") not in PROPOSAL_STATUS:
                    report["frontmatter"].append(
                        {"file": rel, "problem": f"invalid proposal status: {fm.get('status')}"}
                    )
                if fm.get("kind") not in PROPOSAL_KINDS:
                    report["frontmatter"].append(
                        {"file": rel, "problem": f"invalid proposal kind: {fm.get('kind')}"}
                    )

        if fm:
            sources = fm.get("sources")
            if isinstance(sources, list):
                for src in sources:
                    cleaned = src.strip().strip("\"'")
                    if cleaned.startswith("[[") and cleaned.endswith("]]"):
                        cleaned = cleaned[2:-2]
                    cited_sources.add(link_target(cleaned))

    for path in files:
        rel = str(path.relative_to(vault))
        if not rel.startswith(RAW_SOURCE_DIRS):
            continue
        rel_norm = norm(rel)
        if {norm(path.stem), rel_norm, rel_norm[:-3]} & cited_sources:
            continue
        report["unprocessed_sources"].append({"file": rel})

    for path in files:
        rel = str(path.relative_to(vault))
        if not rel.startswith("wiki/") or path.name.startswith("_"):
            continue
        if path not in linked_to:
            report["orphans"].append({"file": rel})

    return report, len(files)


def main() -> int:
    parser = argparse.ArgumentParser(description="Lint the Kibo vault.")
    parser.add_argument("--vault", default=None)
    parser.add_argument("--stale-days", type=int, default=90)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args()

    from vaultpath import find_vault
    vault = Path(args.vault).resolve() if args.vault else find_vault()
    if not vault.is_dir():
        print(f"error: vault not found: {vault}", file=sys.stderr)
        return 2

    report, scanned = compute_report(vault, args.stale_days)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if report["broken_links"] or report["secrets"] else 0

    labels = {
        "secrets": "SECRETS (fix immediately)",
        "broken_links": "Broken links",
        "frontmatter": "Frontmatter problems",
        "unprocessed_sources": "Unprocessed raw sources",
        "orphans": "Orphan wiki pages (nothing links to them)",
        "stale": f"Stale pages (> {args.stale_days} days)",
    }

    print(f"Vault lint: {vault}")
    print(f"Markdown files scanned: {scanned}\n")

    total = 0
    for key in ("secrets", "broken_links", "frontmatter", "unprocessed_sources", "orphans", "stale"):
        items = report[key]
        total += len(items)
        print(f"{labels[key]}: {len(items)}")
        for item in items[:20]:
            detail = item.get("problem") or item.get("link") or item.get("days", "")
            print(f"  - {item['file']}" + (f"  -> {detail}" if detail != "" else ""))
        if len(items) > 20:
            print(f"  ... and {len(items) - 20} more")
        print()

    print(f"Total findings: {total}")
    return 1 if report["broken_links"] or report["secrets"] else 0


if __name__ == "__main__":
    sys.exit(main())
