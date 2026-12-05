"""Self-made skills: draft → owner preview → install → used by router and planner right away.

- Explicit request ("crea una skill que …"): Kibo (or an external AI, if the owner picks it) drafts a structured
  SkillDraft, shows a summary + the exact skill.md, and installs it only after the owner's yes.
- Nightly candidates: the analyst writes them to propuestas/<date>-skills-candidatas.md; the owner ticks
  "- [x] Instalar" in Obsidian and Kibo installs the ticked ones on its next run.
- Installed skills carry `keywords` and `tools` in their frontmatter, so routing needs no code change.
Writes to sistema/skills/ happen only here, only for new files, and only with the owner's approval.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

from pydantic import BaseModel, Field

from .config import TOOLS_DIR, VAULT

sys.path.insert(0, str(TOOLS_DIR))
from vaultlib import find_secret, parse_frontmatter, slugify, today_str  # noqa: E402

SKILLS_DIR = VAULT / "sistema" / "skills"
INDEX = SKILLS_DIR / "_index.md"
CORE = {"query-vault", "ingest-source", "daily-close", "weekly-reflect", "propose-research", "research-topic",
        "create-skill", "onboarding", "delegate-task", "preference", "write-note", "save-chat"}
CANDIDATE_MARK = "<!-- kibo-skill-json:"
ARCHIVE_DAYS = 7


class SkillDraft(BaseModel):
    name: str = Field(description="kebab-case, 2-4 palabras, en español, p. ej. preparar-examen")
    title: str = Field(description="Título corto en español")
    summary: str = Field(description="1-2 frases para el owner: qué hará la skill y cuándo")
    trigger: str = Field(description="Cuándo se activa, en una frase")
    keywords: list[str] = Field(description="2-6 frases en minúsculas que el owner diría para pedirla")
    tools: list[str] = Field(description="Herramientas necesarias, solo de la lista dada")
    weight: str = Field(description="routine o complex")
    inputs: list[str] = Field(description="Qué necesita antes de empezar")
    steps: list[str] = Field(description="3-8 pasos concretos, cada uno una frase imperativa")
    output: str = Field(description="Qué existe al terminar y qué se le dice al owner")
    never: list[str] = Field(description="1-4 límites de seguridad de esta skill (nada que el owner quiera que haga)")


def tool_names() -> list[str]:
    from .planner import TOOL_DESC
    return list(TOOL_DESC)


def normalize(d: SkillDraft) -> SkillDraft:
    """Fix what can be fixed silently: slug name, weight, keyword case."""
    d.name = slugify(d.name, 40)
    if d.weight not in ("routine", "complex"):
        d.weight = "complex" if d.weight.lower().startswith("comp") else "routine"
    d.keywords = [k.lower().strip() for k in d.keywords if len(k.strip()) >= 6][:6]
    return d


def validate(d: SkillDraft) -> list[str]:
    """Problems that block installation (empty list = ok). Normalizes the draft in place."""
    from .router import SKILLS as RULES
    errs = []
    normalize(d)
    if d.name in CORE or (SKILLS_DIR / f"{d.name}.md").exists():
        errs.append(f"ya existe una skill llamada {d.name}")
    bad = [t for t in d.tools if t not in tool_names()]
    if bad:
        errs.append(f"herramientas no válidas: {bad}")
    elif not d.tools:
        errs.append("elige al menos una herramienta")
    if not 2 <= len(d.steps) <= 10:
        errs.append("necesita entre 2 y 10 pasos")
    if not d.never:
        errs.append("añade al menos un límite (algo que nunca debe hacer)")
    if len(d.keywords) < 2:
        errs.append("necesita al menos 2 frases de activación de 6+ letras")
    core_words = {w for _, words in RULES for w in words}
    clash = [k for k in d.keywords if any(w in k or k in w for w in core_words)]
    if clash:
        errs.append(f"frases de activación que ya usan otras skills: {clash}")
    if find_secret(d.model_dump_json()):
        errs.append("contiene algo que parece un secreto")
    return errs


def render(d: SkillDraft) -> str:
    normalize(d)
    q = lambda xs: "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in xs) + "]"  # noqa: E731
    lines = ["---", f"name: {d.name}", "type: skill", f"trigger: {d.trigger}", "executor: local", "version: 1",
             "status: active", f"keywords: {q(d.keywords)}", f"tools: {q(d.tools)}", f"weight: {d.weight}",
             f"created: {today_str()}", "---", "", f"# {d.title}", "", "## Purpose", d.summary, "", "## Inputs",
             *[f"- {x}" for x in d.inputs], "", "## Steps", *[f"{i}. {s}" for i, s in enumerate(d.steps, 1)], "",
             "## Output", d.output, "", "## Never", *[f"- {x}" for x in d.never], ""]
    return "\n".join(lines)


def preview(d: SkillDraft) -> str:
    return (f"Skill «{d.title}» ({d.name})\n{d.summary}\nSe activa con: {', '.join(d.keywords)}\n"
            f"Herramientas: {', '.join(d.tools)} · tipo: {d.weight}\n\n----- sistema/skills/{d.name}.md -----\n"
            f"{render(d)}-----")


def _schema_prompt(description: str, feedback: str = "", previous: SkillDraft | None = None) -> str:
    from .planner import TOOL_DESC
    tools = "\n".join(f"- {k}: {v}" for k, v in TOOL_DESC.items())
    rules = ("Reglas: pasos concretos y verificables; escribir solo con write_wiki/append_line/append_kibo_log/"
             "propuestas; registrar con log_action si escribe. Si la skill necesita información actual o de "
             "internet, pon web_search en tools y dilo en los pasos. En Never pon solo límites de seguridad que "
             "tengan sentido para esta skill (p. ej. no inventar datos, no tocar privado/); no prohíbas nada que el "
             "owner no haya pedido prohibir.")
    head = (f"Diseña una skill (procedimiento reutilizable) para Kibo, un asistente local sobre un vault de "
            f"Obsidian. Petición del owner: «{description}».\nHerramientas disponibles:\n{tools}\n{rules}")
    if not previous:
        return head
    return (f"{head}\n\nBorrador actual:\n{previous.model_dump_json()}\n\n"
            f"CAMBIO QUE PIDE EL OWNER (manda sobre el borrador y sobre las reglas de arriba): «{feedback}».\n"
            "Devuelve el borrador con ese cambio aplicado de verdad: añade, quita o reescribe lo que haga falta "
            "(tools, steps, never, inputs, output, summary) y deja igual todo lo demás. Si el cambio contradice "
            "algo del borrador (por ejemplo un Never), quita eso.")


def draft_local(description: str, feedback: str = "", previous: SkillDraft | None = None) -> SkillDraft:
    """Structured draft with the strongest local profile that fits in RAM."""
    return local_structured(_schema_prompt(description, feedback, previous), SkillDraft)


def local_structured(prompt: str, output_type, max_tokens: int = 2500):
    """Fill a pydantic structure with the strongest local profile that fits in RAM."""
    from pydantic_ai import Agent
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    from . import agent, server
    from .config import BASE_URL
    from .router import Route
    choice = agent.choose_profile(Route("create-skill", "complex", False, []))
    server.ensure(choice.profile)
    model = OpenAIChatModel(choice.profile.model, provider=OpenAIProvider(base_url=BASE_URL, api_key="local"))
    bot = Agent(model, output_type=output_type, retries=3,
                instructions="Responde en español rellenando exactamente la estructura pedida.",
                model_settings={"temperature": 0.3, "max_tokens": max_tokens,
                                "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}})
    server.touch(busy=True)
    try:
        return bot.run_sync(prompt).output
    finally:
        server.touch(busy=False)


def external_json(prompt: str, executor=None, timeout: int = 900) -> dict:
    """An automatic executor (Claude Code, Codex, Gemini CLI) from an empty folder; expects one JSON object."""
    from .delegate import call
    text, _usage = call(prompt, executor, max_turns=1, timeout=timeout)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError("la IA externa no devolvió JSON")
    return json.loads(m.group(0))


def draft_external(description: str, feedback: str = "", previous: SkillDraft | None = None) -> SkillDraft:
    schema = json.dumps(SkillDraft.model_json_schema(), ensure_ascii=False)
    prompt = (_schema_prompt(description, feedback, previous) +
              f"\n\nDevuelve SOLO un objeto JSON válido con este esquema, sin texto alrededor:\n{schema}")
    return SkillDraft(**external_json(prompt))


def install(d: SkillDraft, approval: str, source: str) -> str:
    """Write the new skill, add it to the index, keep an applied proposal as the audit trail."""
    errs = validate(d)
    if errs:
        raise ValueError("; ".join(errs))
    path = SKILLS_DIR / f"{d.name}.md"
    path.write_text(render(d), encoding="utf-8")
    lines = INDEX.read_text(encoding="utf-8").splitlines()
    last_row = max(i for i, l in enumerate(lines) if l.startswith("| ") and "`" in l)
    lines.insert(last_row + 1, f"| {d.title} | {d.trigger} | local | `{d.name}.md` |")
    INDEX.write_text("\n".join(lines) + "\n", encoding="utf-8")
    prop = VAULT / "propuestas" / f"{today_str()}-skill-{d.name}.md"
    prop.write_text(f"---\ntype: proposal\nkind: skill\nstatus: applied\ncreated: {today_str()}\n"
                    f"approved: {today_str()}\ntags: [proposal, skill]\n---\n\n# Skill: {d.title}\n\n{d.summary}\n\n"
                    f"## Why\n- Origen: {source}.\n\n## Change\n- Nueva skill `sistema/skills/{d.name}.md` "
                    f"(fila añadida a `sistema/skills/_index.md`).\n\n## Decision\nAprobada por el owner el "
                    f"{today_str()}: «{approval}».\n\n## Result\n- Instalada y activa: se usa con «"
                    f"{'», «'.join(d.keywords)}».\n", encoding="utf-8")
    from . import agent
    agent.log(f"[skill] {d.name}", f"Installed skill sistema/skills/{d.name}.md ({source}); approval: {approval}",
              ["skills"], "ok", proposal=prop.relative_to(VAULT).as_posix())
    return path.relative_to(VAULT).as_posix()


def dynamic() -> list[dict]:
    """Installed non-core skills with keywords/tools in frontmatter (read on every run, so new ones count)."""
    out = []
    for p in sorted(SKILLS_DIR.glob("*.md")):
        if p.name.startswith("_") or p.stem in CORE:
            continue
        fm = parse_frontmatter(p.read_text(encoding="utf-8")) or {}
        if fm.get("status") == "active" and fm.get("keywords"):
            kws = [k.strip().strip('"').lower() for k in fm["keywords"]]
            tools = [t.strip().strip('"') for t in fm.get("tools") or []]
            out.append({"name": p.stem, "keywords": kws, "tools": tools, "trigger": fm.get("trigger", ""),
                        "weight": fm.get("weight", "routine")})
    return out


def slash_names() -> dict[str, str]:
    """Every installed skill (core included) for «/name»: name → title (first # heading, else the name)."""
    out = {}
    for p in sorted(SKILLS_DIR.glob("*.md")):
        if not p.name.startswith("_"):
            m = re.search(r"^# (.+)$", p.read_text(encoding="utf-8"), re.M)
            out[p.stem] = m.group(1).strip() if m else p.stem
    return out


# ---------- nightly candidates ----------

def write_candidates(day: str, drafts: list[tuple[SkillDraft, str]]) -> str | None:
    """drafts: (draft, evidence). One proposal file the owner reviews in Obsidian by ticking checkboxes."""
    good = [(d, ev) for d, ev in drafts if not validate(d)]
    if not good:
        return None
    rel = f"propuestas/{day}-skills-candidatas.md"
    parts = [f"---\ntype: proposal\nkind: skill\nstatus: pending\ncreated: {day}\napproved:\n"
             "tags: [proposal, skill, candidates]\n---\n", f"# Skills candidatas del {day}\n",
             "Marca `- [x] Instalar` en las que quieras. Kibo las instala en su siguiente ejecución "
             "(o con `kibo --skills`). Las no marcadas se archivan a los 7 días.\n"]
    for i, (d, ev) in enumerate(good, 1):
        parts.append(f"## {i}. {d.title}\n\n- [ ] Instalar\n\n{d.summary}\n\n**Por qué:** {ev}\n\n"
                     f"**Se activa con:** {', '.join(d.keywords)} · **Herramientas:** {', '.join(d.tools)}\n\n"
                     f"```markdown\n{render(d)}```\n{CANDIDATE_MARK}{d.model_dump_json()} -->\n")
    (VAULT / rel).write_text("\n".join(parts), encoding="utf-8")
    return rel


def install_checked() -> list[str]:
    """Install candidates the owner ticked in Obsidian; mark them; close files with nothing left."""
    done = []
    for p in sorted((VAULT / "propuestas").glob("*-skills-candidatas.md")):
        text = p.read_text(encoding="utf-8")
        fm = parse_frontmatter(text) or {}
        if fm.get("status") != "pending":
            continue
        try:
            age = (dt.date.fromisoformat(today_str()) - dt.date.fromisoformat(str(fm.get("created")))).days
        except ValueError:
            age = 0
        if age > ARCHIVE_DAYS and not re.search(r"^- \[[xX]\] Instalar", text, re.M):
            p.write_text(text.replace("status: pending", "status: rejected", 1) +
                         f"\n_Archivada el {today_str()}: ninguna candidata marcada en {ARCHIVE_DAYS} días._\n",
                         encoding="utf-8")
            continue
        sections = re.split(r"(?=^## \d+\. )", text, flags=re.M)
        changed = False
        for k, sec in enumerate(sections):
            if not re.search(r"^- \[[xX]\] Instalar", sec, re.M):
                continue
            m = re.search(re.escape(CANDIDATE_MARK) + r"(\{.*\}) -->", sec)
            if not m:
                continue
            try:
                d = SkillDraft(**json.loads(m.group(1)))
                rel = install(d, "casilla «Instalar» marcada en Obsidian", f"candidata nocturna {p.name}")
                sections[k] = re.sub(r"^- \[[xX]\] Instalar", f"- ✅ Instalada: `{rel}`", sec, flags=re.M)
                done.append(rel)
            except Exception as exc:  # noqa: BLE001
                sections[k] = re.sub(r"^- \[[xX]\] Instalar", f"- ⚠️ No instalada: {exc}", sec, flags=re.M)
            changed = True
        if changed:
            text = "".join(sections)
            if not re.search(r"^- \[ \] Instalar", text, re.M):
                text = text.replace("status: pending", "status: applied", 1).replace("approved:\n",
                                                                                   f"approved: {today_str()}\n", 1)
            p.write_text(text, encoding="utf-8")
    return done
