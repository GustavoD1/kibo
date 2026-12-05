"""Skills, plans and proposals as plain data for the API (no UI). Errors are ValueError (the API answers 400)."""

from __future__ import annotations

import json
import re

import pydantic

from .. import plans, skills
from ..config import VAULT
from ..skills import CANDIDATE_MARK, CORE, SKILLS_DIR, parse_frontmatter, today_str


def _entry(name: str, text: str) -> dict:
    fm = parse_frontmatter(text) or {}
    m = re.search(r"^# (.+)$", text, re.M)
    body = text[m.end():] if m else re.sub(r"\A---.*?---", "", text, flags=re.S)
    para = next((p.strip() for p in re.split(r"\n\s*\n", body) if p.strip() and not p.strip().startswith(("#", "```"))), "")
    kws = fm.get("keywords")
    return {"name": name, "title": m.group(1).strip() if m else name,
            "summary": fm.get("description") or fm.get("summary") or para,
            "keywords": [k.strip().strip('"') for k in kws] if isinstance(kws, list) else []}


def _installed(core: bool) -> list[dict]:
    return [_entry(p.stem, p.read_text(encoding="utf-8")) for p in sorted(SKILLS_DIR.glob("*.md"))
            if not p.name.startswith("_") and (p.stem in CORE) == core]


def _proposed() -> list[dict]:
    out = []
    for p in sorted((VAULT / "propuestas").glob("*-skills-candidatas.md")):
        text = p.read_text(encoding="utf-8")
        if (parse_frontmatter(text) or {}).get("status") != "pending":
            continue
        for raw in re.findall(re.escape(CANDIDATE_MARK) + r"(\{.*\}) -->", text):
            try:
                d = skills.SkillDraft(**json.loads(raw))
            except (ValueError, pydantic.ValidationError):
                continue
            if not (SKILLS_DIR / f"{d.name}.md").exists():
                out.append({"name": d.name, "title": d.title, "summary": d.summary, "keywords": d.keywords,
                            "file": p.relative_to(VAULT).as_posix(), "draft": d.model_dump()})
    return out


def list_skills() -> dict:
    return {"proposed": _proposed(), "mine": _installed(False), "core": _installed(True)}


def add_skill(draft: dict) -> str:
    try:
        d = skills.SkillDraft(**draft)
    except pydantic.ValidationError as e:
        raise ValueError(str(e)) from None
    if errs := skills.validate(d):
        raise ValueError("; ".join(errs))
    return skills.install(d, "app: añadida a mano", "app")


def list_plans() -> list[dict]:
    out = []
    for rel in plans.pending():
        try:
            p = plans.load(rel)
        except (ValueError, OSError, pydantic.ValidationError):
            continue
        out.append({"file": rel, "goal": p.goal, "summary": plans.summary(p)})
    return out


def list_proposals() -> list[dict]:
    out = []
    for p in sorted((VAULT / "propuestas").glob("*.md"), reverse=True):
        text = p.read_text(encoding="utf-8")
        fm = parse_frontmatter(text) or {}
        if fm.get("status") == "pending":
            m = re.search(r"^# (.+)$", text, re.M)
            out.append({"file": p.relative_to(VAULT).as_posix(), "title": m.group(1).strip() if m else p.stem,
                        "kind": fm.get("kind", ""), "created": str(fm.get("created", ""))})
    return out


def decide(file: str, decision: str, note: str) -> None:
    if decision not in ("approve", "reject"):
        raise ValueError("decisión desconocida (approve o reject)")
    root = (VAULT / "propuestas").resolve()
    path = (VAULT / file).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("propuesta no válida")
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
