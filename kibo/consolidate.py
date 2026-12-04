"""Nightly memory consolidation (phase 4): `kibo --consolidar`.

Deterministic pipeline; the model is only used for narrow, bounded steps (one source per ingest, one recap).
Follows sistema/skills/daily-close.md and weekly-reflect.md, and the signals in sistema/learning-loop.md.
Every write goes through the vault MCP tools, so the same guards apply. Git snapshot before and after.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import json
import re
import subprocess
import sys
from collections import Counter

from . import agent, server
from .config import TOOLS_DIR, PROFILES, STATE_DIR, VAULT
from .router import Route, route

sys.path.insert(0, str(TOOLS_DIR))
import index  # noqa: E402
import mcp_server as vault  # noqa: E402  (tool functions, guards included)
from vaultlib import find_secret, md_files, now, parse_frontmatter, today_str  # noqa: E402

MAX_INGESTS = 5
STALE_QUESTION_DAYS = 7
LOCK = STATE_DIR / "consolidate.lock"
REPORT = STATE_DIR / "last-consolidation.json"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=VAULT, capture_output=True, text=True).stdout.strip()


def snapshot(message: str) -> bool:
    """AGENTS.md section 8: commit before (and after) batch edits. Returns True if something was committed."""
    if not git("status", "--porcelain"):
        return False
    git("add", "-A")
    git("commit", "-q", "-m", message)
    return True


def actions(day: str) -> list[dict]:
    path = VAULT / "raw" / "actions" / f"{day}.jsonl"
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def week_actions(day: str) -> list[dict]:
    d = dt.date.fromisoformat(day)
    out = []
    for i in range(7):
        out += actions((d - dt.timedelta(days=i)).isoformat())
    return out


def digest(day: str) -> dict:
    acts = actions(day)
    main = [a for a in acts if a.get("kind", "action") == "action"]
    feedback = [a for a in acts if a.get("kind") == "feedback"]
    skills = Counter(route(a.get("request", "")).skill for a in main)
    return {
        "day": day,
        "actions": len(main),
        "outcomes": dict(Counter(a.get("outcome") for a in main)),
        "failures": [f"{a['request'][:80]} → {a['action'][:100]}" for a in main if a.get("outcome") != "ok"][:8],
        "feedback": [{"ref": f.get("ref") or f.get("ts"), "text": f.get("feedback") or f.get("text") or "",
                      "sentiment": f.get("sentiment")} for f in feedback],
        "delegations": [{"to": a["delegated_to"], "tokens": a.get("tokens_est", 0)} for a in main
                        if a.get("delegated_to")],
        "skills": dict(skills),
    }


def ingest_pending(report: dict) -> None:
    pending = json.loads(vault.status()).get("unprocessed_sources", [])[:MAX_INGESTS]
    for src in pending:
        r = Route("ingest-source", "complex", False, ["consolidation"])
        choice = agent.choose_profile(r)
        if choice.profile.name != "foco":
            # Evals 2026-12-02: ingest is only reliable on foco. Defer instead of writing bad pages.
            report["deferred"].append(src)
            continue
        try:
            res = agent.run(f"Ingiere {src}", r, choice, agent.Session())
            report["ingested"].append({"source": src, "profile": choice.profile.name, "changes": res.changes})
            agent.log(f"[consolidación] Ingiere {src}", f"Ingested {src} ({choice.profile.name})", res.tools)
        except Exception as exc:  # noqa: BLE001 - one bad source must not stop the night
            report["errors"].append(f"ingest {src}: {str(exc)[:200]}")
            agent.log(f"[consolidación] Ingiere {src}", f"Ingest failed: {exc}", [], "failed")


def queue_text() -> str:
    return (VAULT / "wiki" / "learning-queue.md").read_text(encoding="utf-8")


def add_idea(text: str, report: dict) -> None:
    """Add a learning-queue idea once (dedupe on the topic text)."""
    topic = text.split(" — ")[0]
    if topic.lower() in queue_text().lower():
        return
    try:
        vault.append_line("wiki/learning-queue.md", "Queue", f"- [idea] {text}")
        report["queue_added"].append(topic)
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"queue: {exc}")


def learning_signals(d: dict, report: dict) -> None:
    """learning-loop.md section 2, deterministic parts."""
    today = dt.date.fromisoformat(d["day"])
    cited: Counter = Counter()
    pages = {}
    for p in md_files(VAULT):
        rel = p.relative_to(VAULT).as_posix()
        text = p.read_text(encoding="utf-8")
        for link in re.findall(r"\[\[([^\]|#]+)", text):
            cited[link.rsplit("/", 1)[-1].removesuffix(".md")] += 1
        if rel.startswith("wiki/"):
            pages[rel] = (parse_frontmatter(text) or {}, text)
    for rel, (fm, text) in pages.items():
        stem = rel.rsplit("/", 1)[-1][:-3]
        try:
            updated = dt.date.fromisoformat(str(fm.get("updated", ""))[:10])
        except ValueError:
            updated = today
        oq = text.split("## Open questions", 1)[1].split("\n## ", 1)[0] if "## Open questions" in text else ""
        stale = [q.strip("- ").strip() for q in oq.splitlines() if q.strip().startswith("-") and len(q) > 6]
        if stale and (today - updated).days > STALE_QUESTION_DAYS:
            add_idea(f"P2 {stale[0][:90]} — why: [[{stem}]] open question > {STALE_QUESTION_DAYS} days "
                     "— proposal: none yet", report)
        if fm.get("confidence") == "low" and cited[stem] >= 3:
            add_idea(f"P2 Confirmar {stem} (confidence low, citada {cited[stem]} veces) — why: [[{stem}]] "
                     "— proposal: none yet", report)
    fails = Counter(route(f.split(" → ")[0]).skill for f in d["failures"])
    for skill, n in fails.items():
        if n >= 2:
            add_idea(f"P1 Arreglar fallos repetidos en la skill {skill} ({n} hoy) — why: action log "
                     f"{d['day']} — proposal: none yet", report)


def feedback_to_proposals(d: dict, report: dict) -> None:
    """Owner corrections → preference proposals (never edits preferences.md directly)."""
    existing = " ".join(p.read_text(encoding="utf-8") for p in (VAULT / "propuestas").glob("*.md"))
    for fb in d["feedback"]:
        if not fb["text"] or fb["sentiment"] == "positive" or str(fb["ref"]) in existing:
            continue
        try:
            path = vault.new_proposal(f"Preferencia: {fb['text'][:50]}", "preference")
            text = (VAULT / path).read_text(encoding="utf-8")
            head = re.match(r"\A---\s*\n.*?\n---\s*\n", text, re.DOTALL).group(0)
            body = (f"\n# Preferencia: {fb['text'][:60]}\n\nAñadir a [[preferences]] una línea que recoja esta "
                    f"corrección del owner.\n\n## Why\n- Feedback del {d['day']} (ref `{fb['ref']}`): "
                    f"\"{fb['text']}\"\n\n## Change\n- Línea propuesta para `wiki/preferences.md`: "
                    f"\"{fb['text']}\" (el owner puede reformularla al aprobar).\n\n## Risks\n- Ninguno.\n\n"
                    "## Decision\n<!-- Owner: set status to approved or rejected above. -->\n\n## Result\n")
            vault.write_proposal(path, head + body)
            report["proposals"].append(path)
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"feedback proposal: {exc}")


def weekly(day: str) -> dict:
    acts = [a for a in week_actions(day) if a.get("kind", "action") == "action"]
    out = Counter(a.get("outcome") for a in acts)
    props = Counter(str((parse_frontmatter(p.read_text(encoding='utf-8')) or {}).get("status"))
                    for p in (VAULT / "propuestas").glob("2*.md"))
    return {"actions_7d": len(acts), "ok_share": round(out.get("ok", 0) / max(1, len(acts)), 2),
            "proposals": dict(props),
            "delegated_tokens_7d": sum(a.get("tokens_est") or 0 for a in acts if a.get("delegated_to"))}


def recap_header(d: dict, report: dict) -> str:
    return (f"Consolidación {d['day']}: {d['actions']} acciones ({d['outcomes']}), "
            f"{len(report['ingested'])} fuentes ingeridas, {len(report['queue_added'])} ideas nuevas, "
            f"{len(report['proposals'])} propuestas nuevas.")


def recap(d: dict, report: dict) -> list[str]:
    """Short Spanish recap by the local model; deterministic fallback if the model is unavailable."""
    facts = {k: v for k, v in {**d, **report}.items() if k not in ("errors",) and v}
    lines = [f"Consolidación {d['day']}: {d['actions']} acciones ({d['outcomes']}), "
             f"{len(report['ingested'])} fuentes ingeridas, {len(report['queue_added'])} ideas nuevas, "
             f"{len(report['proposals'])} propuestas nuevas."]
    from . import npu
    if npu.available():  # Neural Engine first: no MLX model has to be loaded for the recap
        try:
            return lines + npu.recap(facts)
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"recap npu: {str(exc)[:150]}")
    try:
        from pydantic_ai import Agent
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider
        from .config import BASE_URL
        prof = PROFILES["diario"]
        server.ensure(prof)
        model = OpenAIChatModel(prof.model, provider=OpenAIProvider(base_url=BASE_URL, api_key="local"))
        bot = Agent(model, instructions="Eres Kibo. Con los datos dados, escribe en español máximo 5 viñetas cortas: qué "
                                        "se hizo, qué falló y por qué, qué queda pendiente para el owner. No repitas "
                                        "totales ni fechas (ya están en la primera línea). Sin inventar, sin saludos, "
                                        "sin preguntas.",
                    model_settings={"temperature": 0.2, "max_tokens": 500,
                                    "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}})
        text = bot.run_sync(json.dumps(facts, ensure_ascii=False)[:6000]).output
        lines += [l.strip(" -*•") for l in text.splitlines() if l.strip(" -*•")][:6]
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"recap model: {str(exc)[:150]}")
    return lines


def day_requests(day: str) -> list[dict]:
    """Owner requests of the day (no internal/consolidation lines), with outcome and skill."""
    out = []
    for a in actions(day):
        req = a.get("request", "")
        if a.get("kind", "action") != "action" or req.startswith("[") or not req.strip():
            continue
        out.append({"request": req[:160], "skill": route(req).skill, "outcome": a.get("outcome")})
    return out


def nightly_analysis(d: dict, report: dict) -> list[str] | None:
    """An external AI analyses the whole day: recap, lessons and skill candidates. None → use the local recap."""
    from . import executors
    from .config import NIGHTLY_ANALYST
    ex = executors.get(NIGHTLY_ANALYST)
    if ex is None or not ex.automatic or not ex.available():
        return None
    from . import skills
    from .delegate import tokens
    reqs = day_requests(d["day"])
    if not reqs:
        return None
    existing = {p.stem: (parse_frontmatter(p.read_text(encoding="utf-8")) or {}).get("trigger", "")
                for p in skills.SKILLS_DIR.glob("*.md") if not p.name.startswith("_")}
    from .planner import SKILL_DESC
    existing.update({k: v for k, v in SKILL_DESC.items() if k not in existing})  # built-in skills too
    schema = json.dumps(skills.SkillDraft.model_json_schema(), ensure_ascii=False)
    prompt = (
        "Eres el analista nocturno de Kibo, un asistente local sobre el vault de Obsidian de su owner. "
        "Analiza su día y responde SOLO un objeto JSON con:\n"
        '- "recap": 3-6 viñetas en español: qué se hizo, qué falló y por qué, qué queda pendiente.\n'
        '- "lessons": 0-3 aprendizajes útiles para mañana (cómo trabajar mejor con el owner).\n'
        '- "candidates": 0-3 skills nuevas, cada una {"evidence": "por qué (cita peticiones)", "skill": '
        f"<objeto con este esquema>}}. Esquema de skill: {schema}\n"
        "Propón una skill solo si hay un patrón real: 2+ peticiones parecidas, fallos repetidos o una "
        "corrección del owner. No dupliques skills existentes. Herramientas válidas: "
        f"{', '.join(skills.tool_names())}. Nada de internet.\n\n"
        f"Skills existentes: {json.dumps(existing, ensure_ascii=False)}\n"
        f"Datos del día: {json.dumps({**d, 'requests': reqs}, ensure_ascii=False)[:12000]}")
    if find_secret(prompt):
        report["errors"].append("analysis: digest looked like it contained a secret; not sent")
        return None
    try:
        data = skills.external_json(prompt, ex, timeout=600)
    except Exception as exc:  # noqa: BLE001
        report["errors"].append(f"{ex.name} analysis: {str(exc)[:200]}")
        agent.log(f"[consolidación] análisis {d['day']}", f"Nightly {ex.name} analysis failed: {exc}", [ex.name],
                  "failed", f"{ex.name}-nightly")
        return None
    drafts = []
    for c in data.get("candidates", [])[:3]:
        try:
            drafts.append((skills.SkillDraft(**c["skill"]), str(c.get("evidence", ""))[:400]))
        except Exception:  # noqa: BLE001
            continue
    rel = skills.write_candidates(d["day"], drafts)
    if rel:
        report["skill_candidates"] = rel
    report["lessons"] = [str(x)[:200] for x in data.get("lessons", [])[:3]]
    agent.log(f"[consolidación] análisis {d['day']}", f"Nightly analysis by {ex.name}: {len(drafts)} skill "
              f"candidates{' in ' + rel if rel else ''}", [ex.name], "ok", f"{ex.name}-nightly",
              tokens(prompt) + tokens(json.dumps(data)))
    return [str(x).strip(" -*•") for x in data.get("recap", [])][:6]


def main(day: str | None = None) -> int:
    STATE_DIR.mkdir(exist_ok=True)
    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("[kibo] Ya hay una consolidación en marcha.")
        return 1
    day = day or today_str()
    report = {"started": now().isoformat(timespec="seconds"), "ingested": [], "queue_added": [],
              "installed_skills": [],
              "proposals": [], "deferred": [], "errors": []}
    report["pre_snapshot"] = snapshot(f"kibo: snapshot before consolidation {day}")
    d = digest(day)
    ingest_pending(report)
    from . import skills
    report["installed_skills"] = skills.install_checked()  # candidates ticked since the last run
    learning_signals(d, report)
    feedback_to_proposals(d, report)
    if dt.date.fromisoformat(day).weekday() == 4:  # Friday → weekly reflect numbers
        report["weekly"] = weekly(day)
    analysis = nightly_analysis(d, report)
    lines = recap(d, report) if analysis is None else [recap_header(d, report)] + analysis
    for line in lines:
        vault.append_kibo_log(line)
    for lesson in report.get("lessons", []):
        vault.append_kibo_log(f"Aprendizaje: {lesson}")
    if report.get("skill_candidates"):
        vault.append_kibo_log(f"Skills candidatas para revisar: [[{report['skill_candidates'][:-3]}]] "
                              "(marca «Instalar» en las que quieras)")
    pending = json.loads(vault.status()).get("proposals", {}).get("pending", [])
    if pending:
        vault.append_kibo_log("Pendiente de tu decisión: " + ", ".join(f"[[{p[:-3]}]]" for p in pending))
    if report["deferred"]:
        vault.append_kibo_log("Fuentes aplazadas (no había RAM para el perfil foco): "
                              + ", ".join(f"[[{p.removesuffix('.md')}]]" for p in report["deferred"]))
    report["index"] = index.build()
    lint = subprocess.run([sys.executable, str(TOOLS_DIR / "lint.py")], cwd=VAULT,
                          capture_output=True, text=True).stdout.strip().splitlines()
    report["lint"] = lint[-1] if lint else ""
    server.stop()  # free the RAM for the night
    agent.log(f"[consolidación] {day}", f"Nightly consolidation: {len(report['ingested'])} ingests, "
              f"{len(report['queue_added'])} queue ideas, {len(report['proposals'])} proposals, "
              f"{len(report['errors'])} errors", ["consolidate"], "ok" if not report["errors"] else "partial")
    report["post_snapshot"] = snapshot(f"kibo: nightly consolidation {day}")
    report["finished"] = now().isoformat(timespec="seconds")
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in report.items() if v}, ensure_ascii=False, indent=1))
    return 0
