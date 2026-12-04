"""Full trajectories of every local run (phase 5 data): what the model saw, called and answered.

Stored append-only in raw/trajectories/YYYY-MM-DD.jsonl (Kibo-written, like raw/actions). The action log
keeps one-line summaries; this keeps the whole conversation so it can become fine-tuning data later.
"""

from __future__ import annotations

import json
import sys

from pydantic_ai.messages import (ModelMessagesTypeAdapter, ModelRequest, ModelResponse, RetryPromptPart,
                                  SystemPromptPart, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart)

from .config import TOOLS_DIR, VAULT

sys.path.insert(0, str(TOOLS_DIR))
from vaultlib import find_secret, now, today_str  # noqa: E402

DIR = VAULT / "raw" / "trajectories"
TOOL_CHARS = 900  # tool results dominate example length; trimmed for training (24 GB budget)


def record(*, request: str, profile: str, model: str, skill: str, weight: str, instructions: str,
           messages: list, answer: str | None, changes: list[str], error: str | None = None,
           tools: list[str] | None = None) -> str:
    ts = now().isoformat(timespec="seconds")
    row = {"ts": ts, "request": request, "profile": profile, "model": model, "skill": skill, "weight": weight,
           "instructions": instructions, "tools": tools, "answer": answer, "changes": changes, "error": error,
           "messages": ModelMessagesTypeAdapter.dump_python(messages, mode="json")}
    text = json.dumps(row, ensure_ascii=False)
    if find_secret(text):  # never store anything that looks like a credential
        return ""
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / f"{today_str()}.jsonl", "a", encoding="utf-8") as f:
        f.write(text + "\n")
    return ts


def to_chat(row: dict) -> list[dict]:
    """PydanticAI messages → OpenAI-style chat messages (the format mlx_lm.lora trains on)."""
    msgs = ModelMessagesTypeAdapter.validate_python(row["messages"])
    out: list[dict] = [{"role": "system", "content": row["instructions"]}]
    for m in msgs:
        if isinstance(m, ModelRequest):
            for p in m.parts:
                if isinstance(p, UserPromptPart):
                    out.append({"role": "user", "content": p.content if isinstance(p.content, str) else str(p.content)})
                elif isinstance(p, ToolReturnPart):
                    out.append({"role": "tool", "tool_call_id": p.tool_call_id, "name": p.tool_name,
                                "content": p.model_response_str()[:TOOL_CHARS]})
                elif isinstance(p, RetryPromptPart):
                    out.append({"role": "tool" if p.tool_name else "user", "tool_call_id": p.tool_call_id,
                                "name": p.tool_name, "content": p.model_response()[:2000]})
                elif isinstance(p, SystemPromptPart):
                    out[0]["content"] += "\n\n" + p.content
        elif isinstance(m, ModelResponse):
            text = "".join(p.content for p in m.parts if isinstance(p, TextPart))
            calls = [{"id": p.tool_call_id, "type": "function",
                      "function": {"name": p.tool_name, "arguments": p.args_as_dict()}}
                     for p in m.parts if isinstance(p, ToolCallPart)]
            msg: dict = {"role": "assistant", "content": text}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out
