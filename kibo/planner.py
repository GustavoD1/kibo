"""Planner on the Neural Engine: picks skill, tools and sub-steps before any MLX model is loaded.

The Apple on-device model fills a runtime JSON schema (guided generation), so it can only answer with
valid skill and tool names. Deterministic rules still win where they are certain (router.py), and each
skill has a fixed tool allowlist the planner can only narrow, never widen.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field

from . import npu

SKILL_DESC = {
    "query-vault": "responder preguntas con lo que hay en el vault",
    "ingest-source": "convertir una fuente de raw/ en páginas del wiki",
    "daily-close": "cerrar el día: resumen, pendientes, aprendizaje",
    "weekly-reflect": "revisión semanal del log y propuestas de mejora",
    "propose-research": "pedir permiso para investigar algo en internet",
    "preference": "registrar una preferencia o corrección del owner como propuesta",
    "write-note": "crear o ampliar una nota del wiki con información que da el owner",
    "onboarding": "conocer al owner y proponer líneas para su perfil",
}
TOOL_DESC = {
    "semantic_search": "buscar en el vault por significado",
    "search": "buscar palabras exactas en el vault",
    "read_note": "leer una nota",
    "list_notes": "listar notas de una carpeta",
    "status": "estado: fuentes pendientes, propuestas, cola",
    "write_wiki": "crear una página del wiki",
    "append_line": "añadir una línea a una página existente",
    "new_proposal": "crear una propuesta para que la apruebe el owner",
    "write_proposal": "rellenar una propuesta",
    "append_kibo_log": "escribir en el diario de hoy",
    "log_action": "registrar lo hecho en el log",
    "web_search": "buscar en internet (Kibo busca antes de empezar y le da los resultados; solo el tema, nunca datos "
                  "personales)",
}
WEB = "web_search"  # not an MCP tool: Kibo runs the search itself before the skill (see __main__.handle_one)
# Allowlist per skill: the planner may pick a subset, never something outside it.
SKILL_TOOLS = {
    "query-vault": ["semantic_search", "search", "read_note", "list_notes"],
    "ingest-source": ["read_note", "semantic_search", "list_notes", "write_wiki", "append_line", "log_action"],
    "daily-close": ["status", "list_notes", "read_note", "append_kibo_log", "append_line", "new_proposal",
                    "write_proposal", "log_action"],
    "weekly-reflect": ["status", "list_notes", "read_note", "search", "append_kibo_log", "append_line",
                       "new_proposal", "write_proposal", "log_action"],
    "propose-research": ["semantic_search", "search", "list_notes", "new_proposal", "write_proposal",
                         "append_line", "log_action"],
    "preference": ["new_proposal", "write_proposal", "log_action"],
    "write-note": ["semantic_search", "read_note", "write_wiki", "append_line", "log_action"],
    "onboarding": ["read_note", "semantic_search", "new_proposal", "write_proposal", "log_action"],
    "create-skill": ["list_notes", "read_note", "search", "new_proposal", "write_proposal", "log_action"],
    "research-topic": ["read_note", "list_notes", "write_wiki", "append_line", "log_action"],
}
READING = {"semantic_search", "search", "read_note", "list_notes", "status"}  # all a private chat may use
ALWAYS = {"log_action"}  # writes must be logged; cheap to include for writing skills

INSTRUCTIONS = ("You are the planner of a personal assistant. Pick the skill and the smallest set of tools for "
                "the request. Use 1 step unless the request has clearly separate parts. Reading questions never "
                "need writing tools. Notes/ideas the owner dictates use write-note. 'Prefiero/recuerda que' use "
                "preference.")


@dataclass
class Step:
    task: str
    skill: str
    tools: list[str]


@dataclass
class Plan:
    weight: str
    delegate: bool
    steps: list[Step] = field(default_factory=list)
    source: str = "npu"


def tools_for(skill: str) -> list[str]:
    """Allowlist for a core skill, or the `tools` a self-made skill declares in its frontmatter."""
    if skill in SKILL_TOOLS:
        return SKILL_TOOLS[skill]
    from .skills import dynamic
    valid = set(TOOL_DESC)
    for sk in dynamic():
        if sk["name"] == skill:
            # log_action never: Kibo logs every answer itself, and alone it made Qwen call it 40 times (2026-12-07)
            own = [t for t in sk["tools"] if t in valid and t != "log_action"]
            return own if own or sk["tools"] else SKILL_TOOLS["query-vault"]
    return SKILL_TOOLS["query-vault"]


def uses_web(skill: str) -> bool:
    """A skill the owner approved with web_search may search the internet for its requests."""
    return skill != "query-vault" and WEB in tools_for(skill)


def allowed(skill: str, tools: list[str]) -> list[str]:
    allow = [t for t in tools_for(skill) if t != WEB]  # Kibo searches before the skill runs: not a tool to call
    picked = [t for t in tools if t in allow]
    if not picked:
        picked = allow[:]
    if any(t.startswith(("write", "append", "new_")) for t in picked):
        picked += [t for t in ALWAYS if t in allow and t not in picked]
    if skill == "query-vault":  # notes are retrieved up front (agent.with_notes): reading is enough
        picked = [t for t in picked if t != "semantic_search"] or ["read_note", "search"]
    return picked


def _specialist(request: str) -> Plan | None:
    """Trained Qwen3-4B planner (phase 5), only if an approved adapter is configured. ~2.5 GB while it runs."""
    from .config import PLANNER_ADAPTER
    if not PLANNER_ADAPTER:
        return None
    try:
        from mlx_lm import generate, load
        from .finetune import PLANNER_MODEL, PLANNER_SYSTEM
        model, tok = load(PLANNER_MODEL, adapter_path=PLANNER_ADAPTER)
        catalog = json.dumps({k: SKILL_TOOLS.get(k, []) for k in SKILL_DESC}, ensure_ascii=False)
        prompt = tok.apply_chat_template([{"role": "system", "content": PLANNER_SYSTEM.format(catalog=catalog)},
                                          {"role": "user", "content": request}], add_generation_prompt=True,
                                         tokenize=False, enable_thinking=False)
        data = json.loads(generate(model, tok, prompt=prompt, max_tokens=120, verbose=False).strip())
        skill = data.get("skill") if data.get("skill") in SKILL_TOOLS else "query-vault"
        return Plan(data.get("weight", "routine"), False,
                    [Step(request, skill, allowed(skill, data.get("tools", [])))], "specialist")
    except Exception:  # noqa: BLE001 - fall back to the Neural Engine planner
        return None


def plan(request: str) -> Plan | None:
    """Trained specialist if approved, else the Neural Engine planner; None if neither works."""
    spec = _specialist(request)
    if spec:
        return spec
    if not npu.available():
        return None
    payload = json.dumps({"request": request, "skills": SKILL_DESC, "tools": TOOL_DESC}, ensure_ascii=False)
    try:
        proc = subprocess.run([str(npu.AFM), "--plan", "--instructions", INSTRUCTIONS], input=payload,
                              capture_output=True, text=True, timeout=30)
        data = json.loads(proc.stdout)
    except Exception:  # noqa: BLE001
        return None
    steps = [Step(s["task"], s["skill"], allowed(s["skill"], s.get("tools", []))) for s in data.get("steps", [])
             if s.get("skill") in SKILL_DESC]
    if not steps:
        return None
    return Plan(data.get("weight", "routine"), bool(data.get("delegate")), steps)


def fixed(skill: str, weight: str, request: str) -> Plan:
    """Plan from the deterministic router (used when its keywords are certain, or as fallback)."""
    return Plan(weight, False, [Step(request, skill, allowed(skill, SKILL_TOOLS.get(skill, [])))], "rules")
