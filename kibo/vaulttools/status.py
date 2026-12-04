#!/usr/bin/env python3
"""Session dashboard for Kibo. Standard library only. Never reads privado/.

Shows: unprocessed sources, proposals by status, learning queue,
today's daily note, and action outcomes of the last 7 days.

Usage:
    kibo tool status [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import timedelta

from lint import compute_report
from vaultlib import VAULT, now, parse_frontmatter

QUEUE_RE = re.compile(r"^\s*-\s*\[(idea|proposed|approved|done|rejected)\]\s*(.+)$")


def proposals() -> list[dict]:
    out = []
    for path in sorted((VAULT / "propuestas").glob("*.md")):
        if path.name.startswith("_"):
            continue
        fm = parse_frontmatter(path.read_text(encoding="utf-8")) or {}
        out.append({"file": str(path.relative_to(VAULT)), "kind": fm.get("kind"), "status": fm.get("status")})
    return out


def queue() -> list[dict]:
    path = VAULT / "wiki" / "learning-queue.md"
    if not path.exists():
        return []
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = QUEUE_RE.match(line)
        if m:
            items.append({"status": m.group(1), "item": m.group(2).strip()[:100]})
    return items


def actions(days: int = 7) -> dict:
    start = now().date() - timedelta(days=days - 1)
    outcomes, feedback, today_count = Counter(), 0, 0
    today = now().strftime("%Y-%m-%d")
    for path in sorted((VAULT / "raw" / "actions").glob("*.jsonl")):
        if path.stem < start.isoformat():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                outcomes["invalid_line"] += 1
                continue
            if e.get("kind") == "feedback":
                feedback += 1
            else:
                outcomes[e.get("outcome", "?")] += 1
                today_count += path.stem == today
    return {"days": days, "outcomes": dict(outcomes), "feedback": feedback, "today": today_count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Kibo session dashboard.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report, _ = compute_report(VAULT)
    props = proposals()
    q = queue()
    today = now().strftime("%Y-%m-%d")
    data = {
        "date": today,
        "daily_note": (VAULT / "diario" / f"{today}.md").exists(),
        "unprocessed_sources": [i["file"] for i in report["unprocessed_sources"]],
        "lint_problems": {k: len(v) for k, v in report.items() if v and k != "unprocessed_sources"},
        "proposals": {
            "pending": [p["file"] for p in props if p["status"] == "pending"],
            "approved_to_execute": [p["file"] for p in props if p["status"] == "approved"],
            "counts": dict(Counter(p["status"] for p in props)),
        },
        "learning_queue": dict(Counter(i["status"] for i in q)),
        "top_ideas": [i["item"] for i in q if i["status"] == "idea"][:3],
        "actions": actions(),
    }

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0

    print(f"Kibo status — {today}")
    print(f"Daily note: {'yes' if data['daily_note'] else 'missing'}")
    print(f"Unprocessed sources: {len(data['unprocessed_sources'])}")
    for f in data["unprocessed_sources"][:10]:
        print(f"  - {f}")
    print(f"Proposals pending owner: {len(data['proposals']['pending'])}")
    for f in data["proposals"]["pending"]:
        print(f"  - {f}")
    print(f"Proposals approved, to execute: {len(data['proposals']['approved_to_execute'])}")
    for f in data["proposals"]["approved_to_execute"]:
        print(f"  - {f}")
    print(f"Learning queue: {data['learning_queue'] or 'empty'}")
    for i in data["top_ideas"]:
        print(f"  - {i}")
    a = data["actions"]
    print(f"Actions last {a['days']} days: {a['outcomes'] or 'none'} | feedback: {a['feedback']} | today: {a['today']}")
    if data["lint_problems"]:
        print(f"Lint problems: {data['lint_problems']}  (run kibo tool lint)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
