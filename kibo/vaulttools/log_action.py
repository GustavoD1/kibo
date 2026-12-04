#!/usr/bin/env python3
"""Append validated entries to raw/actions/YYYY-MM-DD.jsonl. Standard library only.

The log is append-only. Feedback never edits an old line: it is a new line
with "kind": "feedback" and "ref" pointing to the action's "ts".

Usage:
    kibo tool log_action add --request "..." --action "..." \
        [--tools a,b] [--outcome ok|partial|failed] [--delegated-to ID] \
        [--tokens N] [--proposal propuestas/file.md]
    kibo tool log_action feedback --ref TS --text "..." [--sentiment positive|negative|neutral]
    kibo tool log_action tail [--n 10]
"""

from __future__ import annotations

import argparse
import json
import sys

from vaultlib import VAULT, find_secret, now

ACTIONS = VAULT / "raw" / "actions"
MAX_FIELD = 500


def check_text(name: str, value: str) -> str:
    value = " ".join(value.split())
    if not value:
        sys.exit(f"error: --{name} is empty")
    if len(value) > MAX_FIELD:
        sys.exit(f"error: --{name} longer than {MAX_FIELD} chars; summarize it")
    label = find_secret(value)
    if label:
        sys.exit(f"error: --{name} looks like it contains a secret ({label}); not logged")
    if "privado/" in value:
        sys.exit(f"error: --{name} mentions privado/; not logged")
    return value


def append(entry: dict) -> None:
    ACTIONS.mkdir(parents=True, exist_ok=True)
    day = entry["ts"][:10]
    with (ACTIONS / f"{day}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def all_entries() -> list[dict]:
    out = []
    for path in sorted(ACTIONS.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Append to the Kibo action log.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("add", help="log an action")
    add.add_argument("--request", required=True)
    add.add_argument("--action", required=True)
    add.add_argument("--tools", default="")
    add.add_argument("--outcome", choices=["ok", "partial", "failed"], default="ok")
    add.add_argument("--delegated-to", default=None)
    add.add_argument("--tokens", type=int, default=0)
    add.add_argument("--proposal", default=None, help="approval this action relied on")

    fb = sub.add_parser("feedback", help="attach owner feedback to an earlier action")
    fb.add_argument("--ref", required=True, help="ts of the action")
    fb.add_argument("--text", required=True)
    fb.add_argument("--sentiment", choices=["positive", "negative", "neutral"], default="neutral")

    tail = sub.add_parser("tail", help="show the last entries")
    tail.add_argument("--n", type=int, default=10)

    args = parser.parse_args()
    ts = now().isoformat(timespec="seconds")

    if args.cmd == "add":
        if "web" in args.tools.split(",") and not args.proposal:
            sys.exit("error: web actions need --proposal (an approved research proposal)")
        entry = {
            "ts": ts,
            "kind": "action",
            "request": check_text("request", args.request),
            "action": check_text("action", args.action),
            "tools": [t.strip() for t in args.tools.split(",") if t.strip()],
            "outcome": args.outcome,
            "delegated_to": args.delegated_to,
            "tokens_est": args.tokens,
            "proposal": args.proposal,
            "feedback": None,
        }
        append(entry)
        print(ts)
    elif args.cmd == "feedback":
        if not any(e.get("ts") == args.ref for e in all_entries()):
            sys.exit(f"error: no action with ts {args.ref}")
        append({
            "ts": ts,
            "kind": "feedback",
            "ref": args.ref,
            "feedback": check_text("text", args.text),
            "sentiment": args.sentiment,
        })
        print(ts)
    else:
        for e in all_entries()[-args.n:]:
            print(json.dumps(e, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
