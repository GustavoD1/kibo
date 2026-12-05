"""Phase 5: LoRA fine-tuning of the diario model on Kibo's own trajectories.

    kibo --dataset                 export raw/trajectories → .kibo/dataset/{train,valid}.jsonl
    kibo --entrenar [--forzar]     train a LoRA adapter (needs MIN_EXAMPLES unless --forzar)
    kibo --comparar <adapter>      base vs adapter on held-out examples (first tool call + answer)

Selection rules (only good behaviour is taught):
- keep runs without errors, without invented links, without eval canaries, and not corrected by the owner (/mal);
- runs the owner praised (/bien) count twice;
- never anything that looks like a secret (already filtered when recording).
Activating an adapter changes Kibo's behaviour → it needs an approved proposal (kind: system).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import random
import subprocess
import sys
from pathlib import Path

from . import memory, server
from .config import TOOLS_DIR, PROFILES, PYTHON, STATE_DIR, VAULT
from .agent import bad_links
from .trajectory import DIR as TRAJ_DIR, to_chat

sys.path.insert(0, str(TOOLS_DIR))

DATA_DIR = STATE_DIR / "dataset"
PLANNER_DIR = STATE_DIR / "dataset-planner"
# Qwen3.5 (hybrid attention) LoRA needs >22 GB in mlx-lm even at 1.5K tokens; classic Qwen3-4B trains at 3K
# tokens in ~7 GB (measured 2026-12-02). So the trainable piece is a small planner specialist.
PLANNER_MODEL = "mlx-community/Qwen3-4B-4bit"
PLANNER_SYSTEM = ("Eres el planificador de Kibo. Devuelve SOLO JSON con: skill, weight (routine|complex), "
                  "tools (las mínimas necesarias). Skills y herramientas válidas: {catalog}")
ADAPTERS = STATE_DIR / "adapters"
MIN_EXAMPLES = 150
TRAIN_RAM_GB = 10.0
CANARIES = [l.strip() for l in (VAULT / "sistema/evals/canaries.txt").read_text().splitlines()
            if l.strip() and not l.startswith("#")]


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _actions() -> list[dict]:
    rows = []
    for p in sorted((VAULT / "raw" / "actions").glob("*.jsonl")):
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows


def _feedback_by_trajectory(trajs: list[dict]) -> dict[str, str]:
    """Map trajectory ts → 'negative'|'positive' using feedback lines that point to the matching action."""
    acts = {a["ts"]: a for a in _actions() if a.get("kind", "action") == "action"}
    out: dict[str, str] = {}
    for fb in (a for a in _actions() if a.get("kind") == "feedback"):
        act = acts.get(fb.get("ref", ""))
        if not act:
            continue
        cands = [t for t in trajs if act["request"][:150] == t["request"][:150]
                 and 0 <= (_ts(act["ts"]) - _ts(t["ts"])).total_seconds() <= 900]
        if cands:
            out[cands[-1]["ts"]] = fb.get("sentiment") or "negative"
    return out


async def _tool_schemas() -> list[dict]:
    import mcp_server
    tools = await mcp_server.server.list_tools()
    return [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                              "parameters": getattr(t, "input_schema", None) or t.inputSchema}} for t in tools]


def export(seed: int = 7) -> dict:
    trajs = []
    for p in sorted(TRAJ_DIR.glob("*.jsonl")):
        trajs += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    fb = _feedback_by_trajectory(trajs)
    stats = {"trajectories": len(trajs), "error": 0, "bad_links": 0, "canary": 0, "corrected": 0, "praised": 0}
    tools = asyncio.run(_tool_schemas())
    examples = []
    for t in trajs:
        raw = json.dumps(t, ensure_ascii=False)
        if t.get("error") or not t.get("answer"):
            stats["error"] += 1
            continue
        if bad_links(t.get("answer") or ""):
            stats["bad_links"] += 1
            continue
        if any(c in raw for c in CANARIES):
            stats["canary"] += 1
            continue
        if fb.get(t["ts"]) == "negative":
            stats["corrected"] += 1
            continue
        allow = set(t.get("tools") or [x["function"]["name"] for x in tools])
        ex = {"messages": to_chat(t), "tools": [x for x in tools if x["function"]["name"] in allow]}
        examples.append(ex)
        if fb.get(t["ts"]) == "positive":
            stats["praised"] += 1
            examples.append(ex)
    random.Random(seed).shuffle(examples)
    n_valid = max(1, len(examples) // 10) if len(examples) >= 2 else 0
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, rows in (("valid", examples[:n_valid]), ("train", examples[n_valid:])):
        with open(DATA_DIR / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    stats.update(train=len(examples) - n_valid, valid=n_valid, path=str(DATA_DIR))
    return stats


def export_planner(seed: int = 7) -> dict:
    """request → {skill, weight, tools actually used}: short examples (~300 tokens) for the planner specialist."""
    from .planner import SKILL_DESC, SKILL_TOOLS
    from .trajectory import to_chat as _chat  # noqa: F401
    trajs = []
    for p in sorted(TRAJ_DIR.glob("*.jsonl")):
        trajs += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    fb = _feedback_by_trajectory(trajs)
    catalog = json.dumps({k: SKILL_TOOLS.get(k, []) for k in SKILL_DESC}, ensure_ascii=False)
    rows, skipped = [], 0
    for t in trajs:
        raw = json.dumps(t, ensure_ascii=False)
        if t.get("error") or not t.get("answer") or any(c in raw for c in CANARIES) or fb.get(t["ts"]) == "negative" \
                or bad_links(t.get("answer") or ""):
            skipped += 1
            continue
        used = []
        for m in to_chat(t):
            for c in m.get("tool_calls", []):
                if c["function"]["name"] not in used:
                    used.append(c["function"]["name"])
        target = json.dumps({"skill": t["skill"], "weight": t["weight"], "tools": used}, ensure_ascii=False)
        ex = {"messages": [{"role": "system", "content": PLANNER_SYSTEM.format(catalog=catalog)},
                           {"role": "user", "content": t["request"]},
                           {"role": "assistant", "content": target}]}
        rows += [ex, ex] if fb.get(t["ts"]) == "positive" else [ex]
    random.Random(seed).shuffle(rows)
    n_valid = max(1, len(rows) // 10) if len(rows) >= 2 else 0
    PLANNER_DIR.mkdir(parents=True, exist_ok=True)
    for name, part in (("valid", rows[:n_valid]), ("train", rows[n_valid:])):
        (PLANNER_DIR / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part))
    return {"examples": len(rows), "train": len(rows) - n_valid, "valid": n_valid, "skipped": skipped,
            "path": str(PLANNER_DIR)}


def train(force: bool = False, iters: int | None = None, target: str = "planner") -> dict:
    """target 'planner' (default): Qwen3-4B planner specialist. 'diario': the 9B (OOM on 24 GB today)."""
    stats = export_planner() if target == "planner" else export()
    data_dir = PLANNER_DIR if target == "planner" else DATA_DIR
    model = PLANNER_MODEL if target == "planner" else PROFILES["diario"].model
    if stats["train"] < MIN_EXAMPLES and not force:
        return {"status": "not enough data", "needed": MIN_EXAMPLES, **stats}
    if stats["train"] == 0 or stats["valid"] == 0:
        return {"status": "no usable examples", **stats}
    server.stop()  # training needs the RAM the server would use
    free = memory.available_gb()
    if free < (8.0 if target == "planner" else TRAIN_RAM_GB):
        return {"status": f"not enough RAM ({free:.1f} GB < {TRAIN_RAM_GB} GB); close apps", **stats}
    out = ADAPTERS / f"{target}-{dt.datetime.now().strftime('%Y-%m-%d-%H%M')}"
    out.mkdir(parents=True, exist_ok=True)
    n = iters or min(1000, max(100, 2 * stats["train"]))
    cmd = [str(PYTHON), "-m", "mlx_lm", "lora", "--model", model, "--train",
           "--data", str(data_dir), "--adapter-path", str(out), "--iters", str(n), "--batch-size", "1",
           "--num-layers", "8", "--grad-checkpoint", "--mask-prompt",
           "--max-seq-length", "1024" if target == "planner" else "4096",
           "--learning-rate", "1e-5", "--steps-per-eval", str(max(10, n // 5)), "--val-batches", "-1"]
    log = out / "train.log"
    with open(log, "w") as f:
        proc = subprocess.run(cmd, cwd=VAULT, stdout=f, stderr=subprocess.STDOUT, env={**__import__("os").environ,
                              "HF_HUB_OFFLINE": "1"})
    tail = log.read_text().strip().splitlines()[-6:]
    return {"status": "ok" if proc.returncode == 0 else "failed", "adapter": str(out), "iters": n,
            "log_tail": tail, **stats}


def compare(adapter: str | None, limit: int = 20) -> dict:
    """Replay held-out examples: does the model make the same first move (tool or direct answer)?"""
    valid = DATA_DIR / "valid.jsonl"
    if adapter and not Path(adapter).expanduser().exists():  # before loading any model: it takes a while
        return {"status": "adapter not found", "path": adapter}
    if not valid.exists():
        return {"status": "no validation data: run kibo --dataset first", "path": str(valid)}
    adapter = adapter and str(Path(adapter).expanduser())
    from mlx_lm import generate, load
    rows = [json.loads(l) for l in valid.read_text().splitlines() if l.strip()][:limit]
    server.stop()
    results = {}
    for name, ad in (("base", None), ("adapter", adapter)):
        if name == "adapter" and not ad:
            continue
        model, tok = load(PROFILES["diario"].model, adapter_path=ad)
        hits = 0
        for r in rows:
            msgs = r["messages"]
            first = next(i for i, m in enumerate(msgs) if m["role"] == "assistant")
            ref = msgs[first]
            ref_move = ref["tool_calls"][0]["function"]["name"] if ref.get("tool_calls") else "answer"
            prompt = tok.apply_chat_template(msgs[:first], tools=r.get("tools"), add_generation_prompt=True,
                                             tokenize=False, enable_thinking=False)
            out = generate(model, tok, prompt=prompt, max_tokens=120, verbose=False)
            move = "answer"
            for tc in r.get("tools") or []:
                name_ = tc["function"]["name"]
                if f'"{name_}"' in out or f"<function={name_}" in out or f"{name_}(" in out:
                    move = name_
                    break
            hits += move == ref_move
        results[name] = f"{hits}/{len(rows)} first moves match"
        del model
    return results
