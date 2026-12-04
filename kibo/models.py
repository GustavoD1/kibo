"""Model catalog: which local models fit which Mac. `kibo init` picks a tier by RAM; owners can edit kibo.toml.

`gb` is the peak memory while answering (weights + KV cache for ~8K tokens). Values marked measured=True were
measured with mlx_lm on an M5 Pro / 24 GB; the rest are estimates (weights × 1.1 + 1 GB) until someone measures
them (`kibo --estado` shows the real peak after a run). Sizes of the 4-bit MLX weights are from Hugging Face.

Roles:
  diario  routine answers, always first choice (fast, small)
  foco    harder questions, analysis, long syntheses (needs more free RAM)
  code    Kibo Core: reading and editing a project folder with tools (optional; falls back to foco)
"""

from __future__ import annotations

CATALOG = {
    # key: (hf repo, gb, measured, label, alias, kv_bits, notes)
    "qwen3.5-4b": ("mlx-community/Qwen3.5-4B-4bit", 4.2, False, "Qwen3.5 4B", "qwen", 8, "16 GB Macs: diario"),
    "qwen3.5-9b": ("mlx-community/Qwen3.5-9B-4bit", 5.5, True, "Qwen3.5 9B", "qwen", 8, "diario on 24 GB+"),
    "gemma4-26b": ("mlx-community/gemma-4-26b-a4b-it-4bit", 14.5, True, "Gemma 4 26B", "gemma", None,
                   "MoE (4B active): fast for its size. Its sliding-window KV cache cannot be quantized."),
    "qwen3-coder-30b-3bit": ("mlx-community/Qwen3-Coder-30B-A3B-Instruct-3bit", 15.5, False, "Qwen3 Coder 30B (3-bit)",
                             "coder", 8, "code role on 24 GB: 13.4 GB of weights, close everything else"),
    "qwen3-coder-30b": ("mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit", 19.9, False, "Qwen3 Coder 30B", "coder", 8,
                        "code role on 32 GB+ (17.2 GB of weights: does not fit a 24 GB Mac's GPU budget)"),
    "qwen3.5-35b": ("mlx-community/Qwen3.5-35B-A3B-4bit", 23.4, False, "Qwen3.5 35B", "qwen35", 8,
                    "foco on 36 GB+ (MoE, 3B active)"),
    "qwen3-coder-next": ("mlx-community/Qwen3-Coder-Next-4bit", 50.3, False, "Qwen3 Coder Next", "coder", 8,
                         "code role on 64 GB+ (44.8 GB of weights)"),
    "qwen3.5-122b": ("mlx-community/Qwen3.5-122B-A10B-4bit", 77.6, False, "Qwen3.5 122B", "qwen122", 8,
                     "foco on 96 GB+ (69.6 GB of weights)"),
}

# RAM tiers (total GB) → model per role. The first tier whose minimum fits the machine wins.
TIERS = [
    (96, {"diario": "qwen3.5-9b", "foco": "qwen3.5-122b", "code": "qwen3-coder-next"}),
    (64, {"diario": "qwen3.5-9b", "foco": "qwen3.5-35b", "code": "qwen3-coder-next"}),
    (36, {"diario": "qwen3.5-9b", "foco": "qwen3.5-35b", "code": "qwen3-coder-30b"}),
    (32, {"diario": "qwen3.5-9b", "foco": "gemma4-26b", "code": "qwen3-coder-30b"}),
    (24, {"diario": "qwen3.5-9b", "foco": "gemma4-26b", "code": "qwen3-coder-30b-3bit"}),
    (0, {"diario": "qwen3.5-4b", "foco": "qwen3.5-9b"}),
]

IDLE_MINUTES = {"diario": 20, "foco": 5, "code": 10}


def tier_for(total_gb: float) -> dict[str, str]:
    return next(models for minimum, models in TIERS if total_gb >= minimum)


def total_ram_gb() -> float:
    import subprocess
    try:
        return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**30
    except Exception:  # noqa: BLE001
        return 16.0


def toml_for(total_gb: float) -> str:
    """The [models] section of kibo.toml for this machine."""
    out = ["[models]", 'default = "diario"', ""]
    for role, key in tier_for(total_gb).items():
        repo, gb, measured, label, alias, kv_bits, notes = CATALOG[key]
        out += [f"[models.{role}]", f"# {notes}" + ("" if measured else " · gb estimated"),
                f'model = "{repo}"', f"gb = {gb}", f'label = "{label}"', f'alias = "{alias}"']
        if kv_bits:
            out.append(f"kv_bits = {kv_bits}")
        out += [f"idle_minutes = {IDLE_MINUTES[role]}", ""]
    return "\n".join(out)
