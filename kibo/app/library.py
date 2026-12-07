"""Skills, plans and proposals as plain data for the API (no UI). Errors are ValueError (the API answers 400)."""

from __future__ import annotations

import json
import re

import pydantic

from .. import plans, skills
from ..config import VAULT
from ..skills import CANDIDATE_MARK, CORE, SKILLS_DIR, parse_frontmatter, today_str


def _entry(name: str, text: str, used: dict | None = None) -> dict:
    fm = parse_frontmatter(text) or {}
    m = re.search(r"^# (.+)$", text, re.M)
    body = text[m.end():].strip() if m else re.sub(r"\A---.*?---", "", text, flags=re.S).strip()
    para = next((p.strip() for p in re.split(r"\n\s*\n", re.sub(r"^#+ .*$", "", body, flags=re.M))
                 if p.strip() and not p.strip().startswith("```")), "")
    tools = [t.strip().strip('"') for t in fm.get("tools") or []] if isinstance(fm.get("tools"), list) else []
    return {"name": name, "title": m.group(1).strip() if m else name,
            "summary": skills.unquote(fm.get("description") or fm.get("summary") or fm.get("trigger")) or para,
            "instructions": body, "active": fm.get("status", "active") != "off",
            "web": "web_search" in tools, "write": any(t in skills.WRITE_TOOLS for t in tools),
            "created": str(fm.get("created") or ""), "used": (used or {}).get(name, {"count": 0, "last": ""})}


def _installed(core: bool, used: dict) -> list[dict]:
    return [_entry(p.stem, p.read_text(encoding="utf-8"), used) for p in sorted(SKILLS_DIR.glob("*.md"))
            if not p.name.startswith("_") and (p.stem in CORE) == core]


def _decided(text: str) -> dict[str, str]:
    """name -> instalada|descartada, from the `- <name>: <verdict> (date)` lines under ## Decision."""
    return dict(re.findall(r"^- ([\w-]+): (instalada|descartada) \(", text, re.M))


def _candidates(text: str) -> list[skills.SkillDraft]:
    return [d for d, _ in _with_why(text)]


def _with_why(text: str) -> list[tuple[skills.SkillDraft, str]]:
    """Each candidate with its «Por qué» (the repeated requests behind it), read from its own section."""
    out = []
    for sec in re.split(r"(?=^## \d+\. )", text, flags=re.M):
        for raw in re.findall(re.escape(CANDIDATE_MARK) + r"(\{.*\}) -->", sec):
            try:
                d = skills.SkillDraft(**json.loads(raw))
            except (ValueError, pydantic.ValidationError):
                continue
            why = re.search(r"^\*\*Por qué:\*\* (.+)$", sec, re.M)
            out.append((d, why.group(1).strip() if why else ""))
    return out


def _proposed() -> list[dict]:
    out = []
    for p in sorted((VAULT / "propuestas").glob("*-skills-candidatas.md")):
        text = p.read_text(encoding="utf-8")
        if (parse_frontmatter(text) or {}).get("status") != "pending":
            continue
        done = _decided(text)
        for d, why in _with_why(text):
            if d.name not in done and not (SKILLS_DIR / f"{d.name}.md").exists():
                out.append({"name": d.name, "title": d.title, "summary": d.description, "instructions": d.instructions,
                            "web": d.web, "write": d.write, "why": why, "file": p.relative_to(VAULT).as_posix(),
                            "draft": d.model_dump()})
    return out


def list_skills() -> dict:
    used = skills.usage()
    return {"proposed": _proposed(), "mine": _installed(False, used), "core": _installed(True, used)}


def _draft(draft: dict) -> skills.SkillDraft:
    try:
        return skills.SkillDraft(**draft)
    except pydantic.ValidationError as e:
        raise ValueError(str(e)) from None


def add_skill(draft: dict) -> str:
    d = _draft(draft)
    if errs := skills.validate(d):
        raise ValueError("; ".join(errs))
    return skills.install(d, "app: añadida a mano", "app")


def update_skill(name: str, draft: dict) -> str:
    return skills.update(name, _draft(draft))


def draft_skill(text: str) -> dict:
    """Kibo writes a skill from one sentence (local model); nothing is saved until the owner says Guardar."""
    if not text.strip():
        raise ValueError("cuéntame en una frase qué quieres que sepa hacer")
    try:
        d = skills.draft_local(text.strip()[:1000])
    except Exception as e:  # noqa: BLE001 — the local model failing is a message for the owner, not a 500
        raise ValueError(f"No he podido redactarla: {str(e).splitlines()[0][:200]}") from None
    return skills.normalize(d).model_dump()


def parse_skill(text: str, filename: str = "") -> dict:
    """An imported skill file as a draft for the edit card (saved only with Guardar)."""
    if not text.strip() or len(text) > 100_000:
        raise ValueError("el archivo está vacío o es demasiado grande para ser una skill")
    return skills.parse(text, filename).model_dump()


def set_active(name: str, active: bool) -> None:
    skills.set_active(name, active)


def delete_skill(name: str) -> None:
    skills.delete(name)


def list_plans() -> list[dict]:
    """Pending plans with every step and its state; `next` is the step the owner acts on from Planes."""
    out = []
    for rel in plans.pending():
        try:
            p = plans.load(rel)
        except (ValueError, OSError, pydantic.ValidationError):
            continue
        left = plans.pending_steps(p)
        out.append({"file": rel, "goal": p.goal, "summary": plans.summary(p), "next": left[0] if left else None,
                    "steps": [{"title": s.title, "guide": s.guide, "who": plans.label(s.owner),
                               "mine": s.owner == plans.OWNER, "status": s.status} for s in p.steps]})
    return out


def _plan(file: str) -> "plans.PlanDraft":
    path = _proposal_path(file)
    if "-plan-" not in path.name:
        raise ValueError("eso no es un plan")
    return plans.load(path.relative_to(VAULT.resolve()).as_posix())


def plan_step(file: str, index: int, decision: str) -> None:
    """From Planes: «Saltar» a step, or «Ya lo he hecho» for one of the owner's own steps."""
    p = _plan(file)
    if not 0 <= index < len(p.steps):
        raise ValueError("ese paso no existe")
    s = p.steps[index]
    if decision == "skip" and s.status in ("pending", "failed", "owner"):
        plans.decide(p, index, "rejected", why="saltado desde la app")
    elif decision == "done" and s.owner == plans.OWNER and s.status in ("pending", "owner"):
        plans.decide(p, index, "done", why="hecho por el owner (desde la app)")
    else:
        raise ValueError("ese paso no se puede cambiar así")


def discard_plan(file: str) -> None:
    p = _plan(file)
    for i in plans.pending_steps(p):
        plans.decide(p, i, "rejected", why="plan descartado desde la app")


def list_proposals() -> list[dict]:
    out = []
    for p in sorted((VAULT / "propuestas").glob("*.md"), reverse=True):
        text = p.read_text(encoding="utf-8")
        fm = parse_frontmatter(text) or {}
        if fm.get("status") == "pending":
            m = re.search(r"^# (.+)$", text, re.M)
            out.append({"file": p.relative_to(VAULT).as_posix(), "title": m.group(1).strip() if m else p.stem,
                        "kind": fm.get("kind", ""), "created": str(fm.get("created", "")),
                        "body": re.sub(r"<!--.*?-->\n?", "", re.sub(r"\A---.*?---\s*", "", text, count=1, flags=re.S),
                                           flags=re.S)[:4000]})  # template comments are for the editor
    return out


def _proposal_path(file: str):
    root = (VAULT / "propuestas").resolve()
    path = (VAULT / file).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("propuesta no válida")
    return path


def decide_candidate(file: str, name: str, decision: str, note: str = "") -> None:
    """Install or discard ONE candidate of a *-skills-candidatas.md file and record it; close the file when none is left."""
    if decision not in ("install", "discard"):
        raise ValueError("decisión desconocida (install o discard)")
    path = _proposal_path(file)
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m or (parse_frontmatter(text) or {}).get("status") != "pending":
        raise ValueError("Esta propuesta ya está decidida")
    cands = _candidates(text)
    d = next((c for c in cands if c.name == name), None)
    if d is None or name in _decided(text):
        raise ValueError("esa candidata no está pendiente en esta propuesta")
    if decision == "install":
        add_skill(d.model_dump())  # raises ValueError before anything is written
    line = f"- {name}: {'instalada' if decision == 'install' else 'descartada'} ({today_str()})" + (f" — {note.strip()}" if note.strip() else "")
    h = re.search(r"^## Decision[ \t]*$", text, re.M)
    if h:
        nxt = re.search(r"^## ", text[h.end():], re.M)
        at = h.end() + nxt.start() if nxt else len(text)
        text = text[:at].rstrip("\n") + "\n" + line + "\n" + ("\n" + text[at:] if nxt else "")
    else:
        text = text.rstrip() + f"\n\n## Decision\n\n{line}\n"
    done = _decided(text)
    if all(c.name in done or (SKILLS_DIR / f"{c.name}.md").exists() for c in cands):
        applied = "instalada" in done.values()
        fm = re.sub(r"^status:.*$", "status: " + ("applied" if applied else "rejected"), m.group(1), count=1, flags=re.M)
        if applied:
            fm = re.sub(r"^approved:.*$", f"approved: {today_str()}", fm, count=1, flags=re.M) \
                if re.search(r"^approved:", fm, re.M) else fm + f"\napproved: {today_str()}"
        text = text.replace(m.group(1), fm, 1)
    path.write_text(text, encoding="utf-8")


def decide(file: str, decision: str, note: str) -> None:
    if decision not in ("approve", "reject"):
        raise ValueError("decisión desconocida (approve o reject)")
    path = _proposal_path(file)
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        raise ValueError("la propuesta no tiene frontmatter")
    if (parse_frontmatter(text) or {}).get("status") != "pending":
        raise ValueError("Esta propuesta ya está decidida")
    fm, approved = m.group(1), decision == "approve"
    fm = re.sub(r"^status:.*$", "status: " + ("approved" if approved else "rejected"), fm, count=1, flags=re.M)
    if approved:
        fm = re.sub(r"^approved:.*$", f"approved: {today_str()}", fm, count=1, flags=re.M) \
            if re.search(r"^approved:", fm, re.M) else fm + f"\napproved: {today_str()}"
    text = f"---\n{fm}\n---" + text[m.end():]
    if approved:
        text = text.rstrip() + f"\n\n## Decision\n\n{note.strip()} (desde la app)\n"
    path.write_text(text, encoding="utf-8")
