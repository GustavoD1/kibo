#!/usr/bin/env python3
"""Keyword search over the Kibo vault. Standard library only. Never searches privado/.

Ranking: files matching more distinct terms first, then by weighted hits
(filename and title hits count more). Accents and case are ignored.

Usage:
    kibo tool search "query terms" [--in wiki|raw|diario|propuestas|sistema|all] [--limit 10] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from vaultlib import VAULT, fold, md_files

SCOPES = {
    "wiki": ("wiki/",),
    "raw": ("raw/inbox/", "raw/dictations/", "raw/clips/", "raw/research/", "raw/chats/"),
    "diario": ("diario/",),
    "propuestas": ("propuestas/",),
    "sistema": ("sistema/", "AGENTS.md"),
}
DEFAULT_SCOPE = ("wiki", "raw", "diario", "propuestas")
STOPWORDS = {
    "the", "and", "for", "with", "que", "los", "las", "del", "con", "por", "para",
    "una", "uno", "como", "the", "what", "how", "de", "la", "el", "en", "y", "a", "un",
}


def terms_of(query: str) -> list[str]:
    words = re.findall(r"\w+", fold(query))
    return [w for w in dict.fromkeys(words) if len(w) > 1 and w not in STOPWORDS] or words


def main() -> int:
    parser = argparse.ArgumentParser(description="Search the Kibo vault.")
    parser.add_argument("query")
    parser.add_argument("--in", dest="scope", default="default",
                        choices=["default", "all", *SCOPES.keys()])
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    terms = terms_of(args.query)
    if not terms:
        print("error: empty query", file=sys.stderr)
        return 2

    scopes = SCOPES.keys() if args.scope == "all" else DEFAULT_SCOPE if args.scope == "default" else [args.scope]
    prefixes = tuple(p for s in scopes for p in SCOPES[s])

    results = []
    for path in md_files(VAULT):
        rel = str(path.relative_to(VAULT))
        if not rel.startswith(prefixes) or path.name.startswith("_README"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        folded = fold(text)
        name = fold(path.stem.replace("-", " "))
        title_line = next((fold(l) for l in text.splitlines() if l.startswith("# ")), "")
        matched, score = 0, 0
        for term in terms:
            hits = folded.count(term)
            bonus = 5 * ((term in name) + (term in title_line))
            if hits or bonus:
                matched += 1
                score += min(hits, 20) + bonus
        if not matched:
            continue
        lines = []
        for n, line in enumerate(text.splitlines(), 1):
            if any(t in fold(line) for t in terms):
                lines.append({"line": n, "text": line.strip()[:160]})
            if len(lines) == 3:
                break
        results.append({"file": rel, "matched": matched, "of": len(terms), "score": score, "hits": lines})

    results.sort(key=lambda r: (-r["matched"], -r["score"], r["file"]))
    results = results[: args.limit]

    if args.json:
        print(json.dumps({"terms": terms, "results": results}, indent=2, ensure_ascii=False))
        return 0

    if not results:
        print(f"No results for: {' '.join(terms)}  (try synonyms or the other language)")
        return 1
    for r in results:
        print(f"{r['file']}  [{r['matched']}/{r['of']} terms, score {r['score']}]")
        for h in r["hits"]:
            print(f"    {h['line']}: {h['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
