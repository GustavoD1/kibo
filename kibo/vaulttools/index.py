#!/usr/bin/env python3
"""Semantic index of the vault (local RAG). Needs the project env: `kibo tool index`.

- Embeddings: EmbeddingGemma 300M (MLX, 8-bit), fully local.
- Indexes wiki/, raw sources, diario/ and propuestas/. Never privado/ (md_files excludes it).
- Incremental: only re-embeds files whose content hash changed. Index lives in .kibo/ (git-ignored).

Usage:
    kibo tool index build            # update the index
    kibo tool index query "texto" [--limit 6]
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
import threading
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vaultlib import VAULT, md_files  # noqa: E402

EMBED_MODEL = "mlx-community/embeddinggemma-300m-8bit"
INDEX_DIR = VAULT / ".kibo"
VEC_FILE = INDEX_DIR / "index.npy"
META_FILE = INDEX_DIR / "index.json"
ROOTS = ("wiki/", "raw/inbox/", "raw/dictations/", "raw/clips/", "raw/research/", "raw/chats/", "diario/", "propuestas/")
CHUNK_CHARS = 1200
FRONTMATTER_RE = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)

_model = None
_lock = threading.RLock()


def _load():
    global _model
    if _model is None:
        from mlx_embeddings.utils import load
        _model = load(EMBED_MODEL)
    return _model


def embed(texts: list[str], batch: int = 16) -> np.ndarray:
    model, tok = _load()
    out = []
    for i in range(0, len(texts), batch):
        inp = tok._tokenizer(texts[i:i + batch], padding=True, truncation=True,
                             max_length=512, return_tensors="mlx")
        res = model(inp["input_ids"], attention_mask=inp["attention_mask"])
        out.append(np.array(res.text_embeds, dtype=np.float32))
    return np.concatenate(out) if out else np.zeros((0, 768), dtype=np.float32)


def chunks(rel: str, text: str) -> list[dict]:
    """Split a note into heading-aware chunks of about CHUNK_CHARS."""
    body = FRONTMATTER_RE.sub("", text)
    title = next((l[2:].strip() for l in body.splitlines() if l.startswith("# ")), Path(rel).stem)
    parts, cur, cur_head = [], [], ""
    for line in body.splitlines():
        if line.startswith("#") and sum(len(x) for x in cur) > 200:
            parts.append((cur_head, "\n".join(cur)))
            cur = []
        if line.startswith("#"):
            cur_head = line.lstrip("# ").strip()
        cur.append(line)
        if sum(len(x) for x in cur) > CHUNK_CHARS:
            parts.append((cur_head, "\n".join(cur)))
            cur = []
    if cur and "\n".join(cur).strip():
        parts.append((cur_head, "\n".join(cur)))
    return [{"file": rel, "title": title, "heading": h, "text": t.strip()}
            for h, t in parts if t.strip()]


def indexable() -> dict[str, Path]:
    files = {}
    for p in md_files(VAULT):
        rel = p.relative_to(VAULT).as_posix()
        if rel.startswith(ROOTS) and not rel.endswith("_README.md"):
            files[rel] = p
    return files


def _alone(f):
    """One at a time: Kibo gets the index ready in the background while the owner types (agent.warm)."""
    @functools.wraps(f)
    def run(*a, **k):
        with _lock:
            return f(*a, **k)
    return run


@_alone
def build() -> dict:
    INDEX_DIR.mkdir(exist_ok=True)
    old_meta = json.loads(META_FILE.read_text()) if META_FILE.exists() else {"files": {}, "chunks": []}
    old_vecs = np.load(VEC_FILE) if VEC_FILE.exists() else np.zeros((0, 768), dtype=np.float32)
    files = indexable()
    keep_chunks, keep_rows, new_chunks, file_hashes = [], [], [], {}
    for rel, path in files.items():
        text = path.read_text(encoding="utf-8")
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        file_hashes[rel] = h
        if old_meta["files"].get(rel) == h:
            for i, c in enumerate(old_meta["chunks"]):
                if c["file"] == rel:
                    keep_chunks.append(c)
                    keep_rows.append(i)
        else:
            new_chunks.extend(chunks(rel, text))
    new_vecs = embed([f"title: {c['title']} | text: {c['text']}" for c in new_chunks])
    vecs = np.concatenate([old_vecs[keep_rows] if keep_rows else np.zeros((0, 768), np.float32), new_vecs])
    meta = {"model": EMBED_MODEL, "files": file_hashes, "chunks": keep_chunks + new_chunks}
    np.save(VEC_FILE, vecs)
    META_FILE.write_text(json.dumps(meta, ensure_ascii=False))
    return {"files": len(files), "chunks": len(meta["chunks"]), "re_embedded": len(new_chunks)}


@_alone
def query(text: str, limit: int = 6) -> list[dict]:
    if not META_FILE.exists():
        build()
    meta = json.loads(META_FILE.read_text())
    vecs = np.load(VEC_FILE)
    if len(vecs) == 0:
        return []
    q = embed([f"task: search result | query: {text}"])[0]
    scores = vecs @ q
    best = np.argsort(-scores)[: max(limit * 3, limit)]
    seen, out = set(), []
    for i in best:  # max 2 chunks per file, for variety
        c = meta["chunks"][int(i)]
        if sum(1 for o in out if o["file"] == c["file"]) >= 2:
            continue
        out.append({"file": c["file"], "heading": c["heading"], "score": round(float(scores[i]), 3),
                    "text": c["text"][:600]})
        seen.add(c["file"])
        if len(out) >= limit:
            break
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    q = sub.add_parser("query")
    q.add_argument("text")
    q.add_argument("--limit", type=int, default=6)
    args = ap.parse_args()
    if args.cmd == "build":
        print(json.dumps(build()))
    else:
        print(json.dumps(query(args.text, args.limit), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
