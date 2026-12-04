#!/usr/bin/env python3
"""Create a wiki page or a proposal from the templates in sistema/templates/.

Usage:
    kibo tool new_note person|project|concept|synthesis "Title" [--tags a,b]
    kibo tool new_note proposal "Title" --kind research|skill|preference|system

Prints the created path. Refuses to overwrite an existing file (exit 1).
"""

from __future__ import annotations

import argparse
import sys

from vaultlib import VAULT, slugify, today_str

FOLDERS = {
    "person": "wiki/people",
    "project": "wiki/projects",
    "concept": "wiki/concepts",
    "synthesis": "wiki/syntheses",
    "proposal": "propuestas",
}
KINDS = ("research", "skill", "preference", "system")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a note from a template.")
    parser.add_argument("type", choices=FOLDERS.keys())
    parser.add_argument("title")
    parser.add_argument("--kind", choices=KINDS, help="required for proposals")
    parser.add_argument("--tags", default="")
    args = parser.parse_args()

    if args.type == "proposal" and not args.kind:
        print("error: proposals need --kind", file=sys.stderr)
        return 2

    template = VAULT / "sistema" / "templates" / f"{args.type}.md"
    text = template.read_text(encoding="utf-8")
    today = today_str()
    text = text.replace("{{date:YYYY-MM-DD}}", today).replace("{{title}}", args.title.strip())
    if args.kind:
        text = text.replace("{{kind}}", args.kind)
    if args.tags:
        tags = ", ".join(t.strip() for t in args.tags.split(",") if t.strip())
        text = text.replace("tags: []", f"tags: [{tags}]", 1)

    slug = slugify(args.title)
    name = f"{today}-{slug}.md" if args.type == "proposal" else f"{slug}.md"
    target = VAULT / FOLDERS[args.type] / name
    if target.exists():
        print(f"exists: {target.relative_to(VAULT)}", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(target.relative_to(VAULT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
