"""Self-made skills: draft → owner preview → install → used by router and planner right away.

- Explicit request ("crea una skill que …"): Kibo (or an external AI, if the owner picks it) drafts a structured
  SkillDraft, shows a summary + the exact skill.md, and installs it only after the owner's yes.
- Nightly candidates: the analyst writes them to propuestas/<date>-skills-candidatas.md; the owner ticks
  "- [x] Instalar" in Obsidian and Kibo installs the ticked ones on its next run.
- A skill is name + description + free instructions (2026-12-06). Kibo picks it from the description with the
  Apple on-device model (older skills also have `keywords`); its `tools` follow from «web» and «write».
Writes to sistema/skills/ happen only here, only for new files, and only with the owner's approval.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

from pydantic import BaseModel, Field, model_validator

from .config import TOOLS_DIR, VAULT

sys.path.insert(0, str(TOOLS_DIR))
from vaultlib import find_secret, parse_frontmatter, slugify, today_str  # noqa: E402

SKILLS_DIR = VAULT / "sistema" / "skills"
INDEX = SKILLS_DIR / "_index.md"
CORE = {"query-vault", "ingest-source", "daily-close", "weekly-reflect", "propose-research", "research-topic",
        "create-skill", "onboarding", "delegate-task", "preference", "write-note", "save-chat"}
CANDIDATE_MARK = "<!-- kibo-skill-json:"
ARCHIVE_DAYS = 7


READ_TOOLS = ["semantic_search", "search", "read_note", "list_notes"]
WRITE_TOOLS = ["write_wiki", "append_line", "append_kibo_log", "new_proposal", "write_proposal", "log_action"]


class SkillDraft(BaseModel):
    """A skill is a name, a description and free instructions, like a Claude skill (owner, 2026-12-06: the old
    form had too many fields). Tools follow from two yes/no questions; Kibo picks the skill from the description."""
    name: str = Field(description="kebab-case, 1-3 palabras, en español; también es su comando /nombre")
    description: str = Field(description="1-2 frases: qué hace y cuándo usarla, con lo que diría el owner al pedirla")
    instructions: str = Field(description="Qué debe hacer Kibo, en texto claro y breve (pasos numerados si ayudan)")
    web: bool = Field(False, description="true si necesita buscar en internet")
    write: bool = Field(False, description="true si escribe en las notas del owner")

    @model_validator(mode="before")
    @classmethod
    def _legacy(cls, v):
        """Drafts saved with the old fields (summary, trigger, steps, never, tools…) still load."""
        if not isinstance(v, dict) or "instructions" in v:
            return v
        steps = "\n".join(f"{i}. {x}" for i, x in enumerate(v.get("steps") or [], 1))
        never = "; ".join(v.get("never") or [])
        tools = v.get("tools") or []
        return {"name": v.get("name", ""), "description": " ".join(
                    x for x in (v.get("summary", ""), v.get("trigger", "")) if x).strip(),
                "instructions": steps + (f"\n\nNunca: {never}." if never else ""),
                "web": "web_search" in tools, "write": any(t in WRITE_TOOLS for t in tools)}

    @property
    def title(self) -> str:
        return self.name.replace("-", " ").strip().capitalize()

    @property
    def tools(self) -> list[str]:
        return READ_TOOLS + (WRITE_TOOLS if self.write else []) + (["web_search"] if self.web else [])


def tool_names() -> list[str]:
    from .planner import TOOL_DESC
    return list(TOOL_DESC)


def normalize(d: SkillDraft) -> SkillDraft:
    d.name = slugify(d.name, 40)
    d.description, d.instructions = d.description.strip(), d.instructions.strip()
    return d


def validate(d: SkillDraft, editing: str = "") -> list[str]:
    """Problems that block installation (empty list = ok). Normalizes the draft in place. `editing`: the skill
    being changed, whose own file does not count as a clash."""
    errs = []
    named = bool(d.name.strip())  # slugify("") invents a name
    normalize(d)
    if not named:
        errs.append("ponle un nombre")
    elif d.name in CORE or (d.name != editing and (SKILLS_DIR / f"{d.name}.md").exists()):
        errs.append(f"ya existe una skill llamada {d.name}")
    if not d.description:
        errs.append("describe qué hace y cuándo usarla")
    if not d.instructions:
        errs.append("escribe qué debe hacer Kibo")
    if find_secret(d.model_dump_json()):
        errs.append("contiene algo que parece un secreto")
    return errs


def render(d: SkillDraft, status: str = "active", created: str = "") -> str:
    normalize(d)
    q = lambda xs: "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in xs) + "]"  # noqa: E731
    return "\n".join(["---", f"name: {d.name}", f"description: {json.dumps(d.description, ensure_ascii=False)}",
                      "type: skill", f"status: {status}", f"tools: {q(d.tools)}", f"created: {created or today_str()}",
                      "---", "", f"# {d.title}", "", d.instructions, ""])


def preview(d: SkillDraft) -> str:
    return f"{d.instructions}\n"


def _schema_prompt(description: str, feedback: str = "", previous: SkillDraft | None = None) -> str:
    head = (f"Diseña una skill (un procedimiento reutilizable) para Kibo, el asistente local del owner sobre su vault "
            f"de Obsidian. Petición del owner: «{description}».\n"
            "- name: corto, en kebab-case; el owner podrá usarla escribiendo /name.\n"
            "- description: qué hace y cuándo usarla, en 1-2 frases, con las palabras que diría el owner al pedirla "
            "(Kibo la elige leyendo esto).\n"
            "- instructions: lo que Kibo debe hacer, claro y breve; pasos numerados solo si ayudan. Haz exactamente "
            "lo que pidió el owner: no añadas reglas ni prohibiciones que no pidió.\n"
            "- web: true solo si necesita información actual o de internet. write: true solo si escribe en sus notas.")
    if not previous:
        return head
    return (f"{head}\n\nBorrador actual:\n{previous.model_dump_json()}\n\n"
            f"CAMBIO QUE PIDE EL OWNER (manda sobre el borrador): «{feedback}».\n"
            "Devuelve el borrador con ese cambio aplicado de verdad y deja igual todo lo demás. description e "
            "instructions deben decir lo mismo después del cambio (si cambia lo que dice o hace, cámbialo en las dos).")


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
    lines.insert(last_row + 1, _row(d))
    INDEX.write_text("\n".join(lines) + "\n", encoding="utf-8")
    prop = VAULT / "propuestas" / f"{today_str()}-skill-{d.name}.md"
    prop.write_text(f"---\ntype: proposal\nkind: skill\nstatus: applied\ncreated: {today_str()}\n"
                    f"approved: {today_str()}\ntags: [proposal, skill]\n---\n\n# Skill: {d.title}\n\n{d.description}\n\n"
                    f"## Why\n- Origen: {source}.\n\n## Change\n- Nueva skill `sistema/skills/{d.name}.md` "
                    f"(fila añadida a `sistema/skills/_index.md`).\n\n## Decision\nAprobada por el owner el "
                    f"{today_str()}: «{approval}».\n\n## Result\n- Instalada y activa: Kibo la usa cuando lo pidas "
                    f"así o con /{d.name}.\n", encoding="utf-8")
    from . import agent
    agent.log(f"[skill] {d.name}", f"Installed skill sistema/skills/{d.name}.md ({source}); approval: {approval}",
              ["skills"], "ok", proposal=prop.relative_to(VAULT).as_posix())
    return path.relative_to(VAULT).as_posix()


def _row(d: SkillDraft) -> str:
    return f"| {d.title} | {d.description.replace('|', '/')} | local | `{d.name}.md` |"


def update(name: str, d: SkillDraft) -> str:
    """Rewrite one of the owner's skills from the app's edit card; its status and date stay. A new name renames
    the file (and its /command)."""
    p = _own_path(name)
    fm = parse_frontmatter(p.read_text(encoding="utf-8")) or {}
    if errs := validate(d, editing=name):
        raise ValueError("; ".join(errs))
    out = SKILLS_DIR / f"{d.name}.md"
    out.write_text(render(d, "off" if fm.get("status") == "off" else "active", str(fm.get("created") or "")),
                   encoding="utf-8")
    if out != p:
        p.unlink()
    lines = INDEX.read_text(encoding="utf-8").splitlines()
    INDEX.write_text("\n".join(_row(d) if f"`{name}.md`" in l else l for l in lines) + "\n", encoding="utf-8")
    from . import agent
    renamed = f" (renamed from {name})" if out != p else ""
    agent.log(f"[skill] {d.name}", f"Edited skill sistema/skills/{d.name}.md{renamed} (app, owner's edit)", ["skills"], "ok")
    return out.relative_to(VAULT).as_posix()


WEB_TOOL_RE = re.compile(r"web_search|websearch|webfetch|web_fetch", re.I)
WRITE_TOOL_RE = re.compile(r"\b(write|edit|" + "|".join(WRITE_TOOLS) + r")\b", re.I)


def parse(text: str, filename: str = "") -> SkillDraft:
    """A skill file from anywhere (a Claude SKILL.md, another Kibo's skill, one written by hand) as a draft the
    owner reviews before saving: name and description from the frontmatter, the rest is the instructions."""
    text = text.replace("\r\n", "\n")
    fm = _yaml_frontmatter(text)
    body = re.sub(r"\A---\n.*?\n---\n?", "", text, count=1, flags=re.S).strip()
    head = re.match(r"# ([^\n]+)\n?", body)
    if head:
        body = body[head.end():].strip()
    stem = re.sub(r"\.md$", "", filename.rsplit("/", 1)[-1], flags=re.I)
    name = str(fm.get("name") or "").strip() or (head.group(1) if head else "") or ("" if stem.upper() == "SKILL" else stem)
    para = next((x.strip() for x in re.split(r"\n\s*\n", body) if x.strip() and not x.lstrip().startswith(("#", "```"))), "")
    tools = fm.get("tools") or fm.get("allowed-tools") or []
    tools = " ".join(map(str, tools)) if isinstance(tools, list) else str(tools)
    return SkillDraft(name=slugify(name, 40) if name.strip() else "",
                      description=" ".join(str(fm.get("description") or fm.get("summary") or fm.get("trigger") or "").split()) or para[:300],
                      instructions=body, web=bool(WEB_TOOL_RE.search(tools)), write=bool(WRITE_TOOL_RE.search(tools)))


def _yaml_frontmatter(text: str) -> dict:
    """Skills from elsewhere use full YAML (quotes, `description: >` blocks); the vault reader is flat."""
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    try:
        import yaml  # comes with the MLX stack
        fm = yaml.safe_load(m.group(1)) if m else {}
        return fm if isinstance(fm, dict) else {}
    except Exception:  # noqa: BLE001
        return parse_frontmatter(text) or {}


USED_RE = re.compile(r"\bskill (?:/)?([\w-]+)")


def usage() -> dict[str, dict]:
    """name → {count, last}: answers that used a skill, from the action log (not the [skill] install/edit lines).
    shortcut: counts only answers logged with «skill <name>» (local answers and skill tools), not Claude's."""
    out: dict[str, dict] = {}
    for f in sorted((VAULT / "raw" / "actions").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            if a.get("kind") != "action" or a.get("outcome") != "ok" or str(a.get("request", "")).startswith("[skill]"):
                continue
            names = set(USED_RE.findall(str(a.get("action", "")))) | {
                m.group(1) for t in a.get("tools") or [] if (m := USED_RE.fullmatch(str(t)))}
            for n in names:
                u = out.setdefault(n, {"count": 0, "last": ""})
                u["count"] += 1
                u["last"] = max(u["last"], str(a.get("ts", ""))[:10])
    return out


def unquote(v) -> str:
    """A frontmatter value written with json.dumps (valid YAML for Obsidian) back to plain text."""
    v = str(v or "").strip()
    if v.startswith('"'):
        try:
            return json.loads(v)
        except ValueError:
            return v.strip('"')
    return v


def _own() -> list[tuple]:
    """(path, frontmatter) of every skill the owner or Kibo made (not the core ones)."""
    out = []
    for p in sorted(SKILLS_DIR.glob("*.md")):
        if not p.name.startswith("_") and p.stem not in CORE:
            out.append((p, parse_frontmatter(p.read_text(encoding="utf-8")) or {}))
    return out


def dynamic() -> list[dict]:
    """Active self-made skills (read on every run, so new ones count). Older ones also carry `keywords`."""
    out = []
    for p, fm in _own():
        if fm.get("status") == "active":
            kws = [k.strip().strip('"').lower() for k in fm.get("keywords") or []]
            tools = [t.strip().strip('"') for t in fm.get("tools") or []]
            out.append({"name": p.stem, "keywords": kws, "tools": tools, "weight": fm.get("weight", "routine"),
                        "description": unquote(fm.get("description") or fm.get("trigger"))})
    return out


# 11/14 on a Spanish set (2026-12-06), no false match on «¿qué tiempo hace en Sevilla?» with an «escudo del
# Sevilla» skill: a missed skill costs a /name, a wrong one hijacks a normal question.
MATCH_INSTRUCTIONS = """You pick which skill, if any, a message asks for. A skill fits only when the message asks \
for exactly what its description says, in the situation it describes. A message that only shares a topic or a word \
(a place, a team, a dish, a day) is not a match. Ordinary questions, chat and other requests are 0. When in doubt, 0.
Reply with the skill's number, or 0."""


def match(text: str) -> str | None:
    """The self-made skill this message asks for: an older skill's keywords, else the Apple on-device model reads
    the descriptions (only of skills that share a word with the message). Without that model, only /name."""
    from .router import fold
    sks, t = dynamic(), fold(text)
    for sk in sks:
        if any(fold(k) in t for k in sk["keywords"]):
            return sk["name"]
    from . import npu
    from .core import _words
    words = _words(text)
    cands = [sk for sk in sks if sk["description"] and words & _words(f"{sk['name']} {sk['description']}")][:5]
    if not cands or not npu.available():
        return None
    menu = "\n".join(f"{i}. {sk['description']}" for i, sk in enumerate(cands, 1))
    try:
        out = npu.ask(f"Skills:\n{menu}\n\nMessage: {text.strip()[:600]}\nNumber:", MATCH_INSTRUCTIONS, timeout=10)
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"\d+", out)
    k = int(m.group(0)) if m else 0
    return cands[k - 1]["name"] if 1 <= k <= len(cands) else None


CALL_RE = re.compile(r"^Usa la skill «[^»]*»\.?$")


def web_query(name: str, text: str) -> str:
    """What an owner's skill searches on the web: what the skill is about (its description) plus whatever the owner
    added. Never the earlier turns: «/sevilla» after «te doy permiso» searched «Te doy permiso Sevilla» (2026-12-06)
    and the model made up the link. "" for anything that is not one of the owner's skills."""
    sk = next((s for s in dynamic() if s["name"] == name), None)
    if not sk:
        return ""
    about = " ".join(x for x in re.split(r"(?<=[.!?])\s+", sk["description"])
                     if x and "/" not in x and not re.match(r"(úsal|usal|use it)", x, re.I))
    extra = "" if CALL_RE.match(text.strip()) else text.strip()
    return f"{about} {extra}".strip()[:300] or name.replace("-", " ")


def slash_names() -> dict[str, str]:
    """Every usable skill (core included, switched-off ones not) for «/name»: name → title."""
    out = {}
    for p in sorted(SKILLS_DIR.glob("*.md")):
        if p.name.startswith("_"):
            continue
        text = p.read_text(encoding="utf-8")
        if p.stem not in CORE and (parse_frontmatter(text) or {}).get("status") == "off":
            continue
        m = re.search(r"^# (.+)$", text, re.M)
        out[p.stem] = m.group(1).strip() if m else p.stem
    return out


def _own_path(name: str):
    p = SKILLS_DIR / f"{name}.md"
    if name in CORE or name.startswith("_") or not re.fullmatch(r"[\w-]+", name) or not p.is_file():
        raise ValueError(f"no hay ninguna skill tuya llamada {name}")
    return p


def set_active(name: str, active: bool) -> None:
    """Switch one of the owner's skills on or off; an off skill keeps its file but Kibo never uses it."""
    p = _own_path(name)
    text = p.read_text(encoding="utf-8")
    status = "active" if active else "off"
    new, n = re.subn(r"^status:.*$", f"status: {status}", text, count=1, flags=re.M)
    if not n:
        new = text.replace("---\n", f"---\nstatus: {status}\n", 1)
    p.write_text(new, encoding="utf-8")
    from . import agent
    agent.log(f"[skill] {name}", f"Skill {'switched on' if active else 'switched off'} (app)", ["skills"], "ok")


def delete(name: str) -> None:
    """Remove one of the owner's skills and its row in the index (the vault's git history keeps it)."""
    p = _own_path(name)
    p.unlink()
    lines = INDEX.read_text(encoding="utf-8").splitlines()
    INDEX.write_text("\n".join(l for l in lines if f"`{name}.md`" not in l) + "\n", encoding="utf-8")
    from . import agent
    agent.log(f"[skill] {name}", f"Deleted skill sistema/skills/{name}.md (app, owner's yes)", ["skills"], "ok")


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
        parts.append(f"## {i}. {d.title}\n\n- [ ] Instalar\n\n{d.description}\n\n**Por qué:** {ev}\n\n"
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
