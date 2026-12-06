"""Kibo CLI.

    kibo                               Kibo Core: the chat, working on the current folder if you are in one
                                       (not in ~ or the vault); / shows the commands, Ctrl+R to talk
    kibo core [carpeta]                the same, on another folder
    kibo "pregunta o tarea"            one request
    kibo --perfil foco "..."           force a profile (still checks RAM)
    kibo --estado                      RAM, profiles and loaded model
    kibo --parar                       stop the model server and free its RAM
    kibo --consolidar                  nightly memory consolidation (daily close)
    kibo --voz [--hablar]              dictate a request or a note ("apunta …"); --hablar reads answers aloud
    kibo --skills                      install skill candidates ticked in Obsidian
    kibo --dataset | --entrenar [--forzar] | --comparar <adaptador>   phase 5 (LoRA)
    kibo --mal "texto"                 correct Kibo's last answer (becomes a preference proposal)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

from . import agent, delegate, executors, lang, memory, npu, planner, plans, server, ui
from . import skills as skills_mod
from .config import TOOLS_DIR, PROFILES, SAFETY_GB, VAULT
from .router import LINK_RE, NO_WEB_RE, explicit_executor, local_first, route, split_steps, wants_web

sys.path.insert(0, str(TOOLS_DIR))


def status() -> None:
    ui.status_table(memory.available_gb(), npu.available(), server.current(), PROFILES, SAFETY_GB)


def record_feedback(text: str, sentiment: str, request: str | None = None) -> tuple[bool, str]:
    """Attach the owner's correction or approval to Kibo's last action (learning-loop signal): (recorded, message)."""
    from vaultlib import today_str
    if not text.strip():
        return False, "Dime qué cambiar: /mal <qué hice mal>"
    log = VAULT / "raw" / "actions" / f"{today_str()}.jsonl"
    rows = [json.loads(l) for l in log.read_text().splitlines() if l.strip()] if log.exists() else []
    if request:  # feedback on a specific answer: the newest action with that request (a [core:…] tag may precede it)
        head = request[:150]
        lastrow = next((r for r in reversed(rows) if r.get("kind", "action") == "action"
                        and re.sub(r"^\[core:[^\]]*\] ", "", r.get("request", "")).startswith(head)), None)
    else:
        lastrow = next((r for r in reversed(rows) if r.get("kind", "action") == "action"  # owner's turns, folder too
                        and (not r.get("request", "").startswith("[") or r["request"].startswith("[core:"))), None)
    if not lastrow:
        return False, "No hay ninguna respuesta de hoy a la que asociar el comentario."
    subprocess.run([sys.executable, str(TOOLS_DIR / "log_action.py"), "feedback", "--ref", lastrow["ts"],
                    "--text", text, "--sentiment", sentiment], cwd=VAULT, check=True, capture_output=True)
    return True, ("Anotado. Lo tendré en cuenta en el cierre de esta noche." if sentiment == "negative"
                  else "¡Gracias! Lo guardo como buen ejemplo.")


def feedback(text: str, sentiment: str) -> None:
    ok, msg = record_feedback(text, sentiment)
    (ui.ok if ok else ui.warn)(msg)


def offer_delegation(text: str, kind: str, session: agent.Session | None = None) -> str | None:
    """Delegation router: reuse first, then the default external AI (owner's yes, daily budget) or a manual one."""
    with ui.thinking("Buscando si ya lo resolví antes…"):
        prev = delegate.find_previous(text)
    if prev:
        ui.info(f"Ya delegué algo parecido: «{ui.human(prev['file'])}».")
        if ui.ask("¿Te sirve esa respuesta?  s = sí (por defecto) · n = no", "s",
                  options=[("s", "Sí"), ("n", "No")]) in ("s", "si", "sí", "y"):
            ui.answer(prev["text"], "kibo", 0.0, trace=[f"reutilizada: {prev['file']}"])
            agent.log(text, f"Reused earlier delegated answer {prev['file']}", ["semantic_search"])
            return prev["text"]
    try:
        brief = delegate.build_briefing(text, kind, _history(text, session))
    except Exception as exc:  # noqa: BLE001 - privacy gate or index failure
        ui.error(f"No preparo la delegación: {exc}")
        return None
    auto, hand = executors.default(), executors.manual()
    left = delegate.budget_left()
    ui.info(f"Esto es mejor delegarlo. Briefing listo (~{brief.tokens_est} tokens, {len(brief.excerpts)} "
            f"extractos de tus notas, nada privado).")
    opts = (f"m = {hand.label} a mano · " if hand else "") + "v = ver briefing"
    if auto and left > 0:
        question = f"¿Se lo paso a {auto.label}? ({delegate.budget_text()})  s = sí · n = no · {opts}"
    elif auto:
        question = f"{auto.label}: límite de hoy alcanzado.  {opts} · n = no"
    else:
        question = f"No tienes ninguna IA externa automática configurada.  {opts} · n = no"
    while True:
        choice = ui.ask(question, "n", options=[
            *([("s", f"Sí, a {auto.label}")] if auto and left > 0 else []),
            *([("m", f"{hand.label} a mano")] if hand else []), ("v", "Ver briefing"), ("n", "No")])
        if choice not in ("v", "ver"):
            break
        ui.say(brief.text, "dim", (1, 4))
    if choice in ("s", "si", "sí", "y") and auto and left > 0:
        return _external_answer(auto, text, brief, "delegado")
    if choice == "m" and hand:
        manual_prompt(hand, text, brief=brief)
        return None
    ui.info("No delego.")
    return None


def _same_skill(a, b) -> bool:
    return a.model_dump(exclude={"name"}) == b.model_dump(exclude={"name"})


def save_chat_flow(text: str, session: agent.Session) -> str | None:
    """«Guarda este chat en memoria»: raw/chats/ copy + wiki draft that cites it (sistema/skills/save-chat.md)."""
    from . import savechat
    try:
        with ui.thinking("Guardando el chat en tu memoria…"):
            raw, wiki, err = savechat.save(session.log)
    except ValueError as exc:
        ui.warn(f"No lo guardo: {exc}.")
        return None
    if wiki:
        agent.log(text, f"Saved chat to {raw} and drafted {wiki}", ["save_chat", "write_wiki"])
        out = (f"Guardado en tu memoria: la conversación en {raw} y un borrador en {wiki} con lo decidido y lo "
               "pendiente. En un chat nuevo, «retoma lo de …» lo encuentra.")
        ui.ok(out)
        return out
    agent.log(text, f"Saved chat to {raw}; wiki draft failed: {err}", ["save_chat"], "partial")
    ui.warn(f"He copiado la conversación en {raw}, pero no he podido escribir el borrador en wiki/ ({err}). "
            "Pídeme «ingiere " + raw + "» más tarde.")
    return None


# «¿qué skills tengo?»: the model guessed («perfil», «cola de aprendizaje»); the list is on disk, read it.
SKILLS_Q = re.compile(r"^(?=.*\b(skills?|habilidades)\b)(?=.*\b(qu[eé]|cu[aá]les|lista\w*|dime|tengo|tienes|"
                      r"mis|which|what|my)\b)(?!.*\b(crea|creame|créame|haz|hazme|nueva|create|make)\b)", re.I)


def list_skills_flow() -> str:
    from .app.library import list_skills
    s = list_skills()
    line = lambda e: f"- {e['title']} ({e['name']})" + (f": {e['summary']}" if e["summary"] else "")  # noqa: E731
    out = ["Tus skills:", *map(line, s["mine"])] if s["mine"] else ["Aún no tienes skills propias."]
    out += ["", "Las de Kibo: " + ", ".join(e["title"] for e in s["core"]) + "."]
    if s["proposed"]:
        out += ["", f"Kibo te propone {len(s['proposed'])}: " + ", ".join(e["title"] for e in s["proposed"]) + "."]
    text = "\n".join(out)
    ui.say(text, None, (1, 2))
    return text


EDIT_SKILL_RE = re.compile(r"\b(?:ed[ií]t|camb[ií]|modif[ií]c|actualiz|mej[oó]r|m[eé]t[ea]|a[ñn]?[aá]d[ei]|qu[ií]t|"
                           r"corr[ií]g|renombr)\w*\b[^.?!]{0,60}\bskill\b|"
                           r"\bskill\b[^.?!]{0,60}\b(?:ed[ií]t|camb[ií]|modif[ií]c|actualiz|mej[oó]r|corr[ií]g|renombr)", re.I)
POINTS_BACK_RE = re.compile(r"\b(eso|esto|lo que (?:me )?(?:has|dices|propones|acabas)|tu propuesta|tu idea|"
                            r"lo de antes|lo que te he dicho)\b", re.I)


def skill_to_edit(text: str) -> str | None:
    """«edítame la skill prueba2», «mete eso en la skill /sevilla»: which of the owner's skills to change
    (2026-12-06: Kibo answered that it could not edit skills). "" when it asks to change a skill without naming
    one of theirs; None when the message is not about changing a skill."""
    from . import skills
    if not EDIT_SKILL_RE.search(text):
        return None
    names = sorted((p.stem for p, _ in skills._own()), key=len, reverse=True)
    return next((n for n in names if re.search(rf"(?<![\w-])/?{re.escape(n)}(?![\w-])", text, re.I)), "")


def edit_skill_flow(name: str, text: str, session: agent.Session) -> None:
    """Change one of the owner's skills from the chat: same draft → preview → save loop as creating one; the
    owner's «s» saves it. A change that points back («mete eso en la skill») gets Kibo's last answer."""
    from . import skills
    own = [p.stem for p, _ in skills._own()]
    if not own:
        ui.info("Aún no tienes skills propias que cambiar. Pídeme una: «crea una skill que…».")
        return
    if not name:
        if not ui.interactive():
            ui.warn("¿Qué skill cambio? Dímelo con su nombre, p. ej. «cambia la skill " + own[0] + "».")
            return
        name = ui.ask("¿Qué skill cambio?", "", options=[(n, n) for n in own] + [("", "Ninguna")])
        if name not in own:
            ui.info("Vale, no cambio ninguna.")
            return
    change = text
    if POINTS_BACK_RE.search(text) and session.turns:
        change += f" (se refiere a lo último que le dijo Kibo: «{(session.turns[-1][1] or '')[:1500]}»)"
    create_skill_flow(text, editing=name, change=change)


def create_skill_flow(text: str, editing: str = "", change: str = "") -> None:
    """Owner asked for a skill, or (editing = its name) to change one of theirs: draft → show it → save / change /
    discard. Nothing is written without the owner's «s»."""
    from . import skills
    if not ui.interactive():
        ui.warn(("Cambiar" if editing else "Crear") + " skills necesita tu confirmación: pídemelo en el chat de Kibo.")
        return
    ext = executors.default()
    who = ui.ask("¿Quién redacta la skill?  l = yo, en local (por defecto)"
                 + (f" · c = {ext.label}" if ext else ""), "l",
                 options=[("l", "Yo, en local"), *([("c", ext.label)] if ext else [])])
    drafter = skills.draft_external if who == "c" and ext and delegate.budget_left() > 0 else skills.draft_local
    draft, fb = None, ""
    if editing:  # the skill as it is now is the draft; the owner's words are the change
        draft = skills.parse(skills._own_path(editing).read_text(encoding="utf-8"), f"{editing}.md")
        draft.name, text, fb = editing, draft.description, change or text
    for _ in range(4):
        err, before = None, draft
        with ui.thinking("Redactando la skill…" if not fb else "Aplicando el cambio…"):
            try:
                draft = drafter(text, fb, before)
                if before is not None and _same_skill(draft, before):  # the model ignored the change: once more
                    draft = drafter(text, f"{fb}. El borrador anterior NO cambió nada: aplica este cambio ahora.",
                                    before)
            except Exception as exc:  # noqa: BLE001
                err = exc
        if err:
            ui.error(f"No he podido redactarla: {err}")
            return
        if before is not None and _same_skill(draft, before):
            ui.warn(f"No he conseguido aplicar «{fb}»: el borrador sigue igual. Prueba a decirlo de otra forma o "
                    "elige c (otra IA) al crearla.")
        if drafter is skills.draft_external:
            agent.log(text, f"Delegated skill draft to {ext.name}", [ext.name], "ok", ext.name,
                      delegate.tokens(text) + 2000)
        errs = skills.validate(draft, editing=editing)
        # what it does and what Kibo will do, as the owner would read it: no frontmatter, no file (2026-12-06)
        ui.panel(skills.preview(draft), f"{draft.title} · /{draft.name}", "md", subtitle=draft.description)
        if draft.web:
            ui.info("🌐 Podrá buscar en internet (solo el tema de tu petición, nunca datos personales).")
        if draft.write:
            ui.info("✎ Podrá escribir en tus notas (siempre como borrador).")
        for e in errs:
            ui.warn(e)
        choice = ui.ask("¿Es lo que buscas?  s = guardar · e = cambiar algo · n = descartar", "n",
                         options=[("s", "Guardar"), ("e", "Cambiar algo"), ("n", "Descartar")])
        if choice in ("s", "si", "sí") and not errs:
            if editing:
                skills.update(editing, draft)
                ui.ok(f"Skill cambiada. La usaré así a partir de ahora, también con /{draft.name}.")
                return
            skills.install(draft, "sí (en el chat, tras ver la vista previa)", f"petición del owner: «{text[:120]}»")
            ui.ok(f"Skill guardada. La usaré cuando me lo pidas así, o con /{draft.name}. La encuentras en Skills.")
            return
        if choice in ("e", "s", "si", "sí"):
            fb = ui.ask("¿Qué cambio?") or "; ".join(errs)
            continue
        ui.info("Vale, la dejo como estaba." if editing else "Descartada, no he guardado nada.")
        agent.log(text, "Skill draft discarded by owner", ["skills"], "ok")
        return
    ui.warn("Demasiadas vueltas: la descarto. Pídemela de nuevo con más detalle.")


YES = ("s", "si", "sí", "y")


def _show_plan(plan, title: str) -> None:
    ui.panel(plans.summary(plan), f"[bold]{title}[/]",
             subtitle=f"[dim]planificado por {plans.label(plan.planner)}[/]")


def _review_plan(goal: str, plan, planner, keep: int = 0, feedback: str = "", context: str = ""):
    """Draft (or redraft from step keep+1) until the owner says yes; None if discarded."""
    for _ in range(6):
        if feedback or plan is None:
            with ui.thinking("Analizando y dividiendo en pasos…" if plan is None else "Rehaciendo el plan…"):
                try:
                    plan = plans.draft(goal, context or (plan.context if plan else ""), feedback, plan, planner, keep)
                except Exception as exc:  # noqa: BLE001
                    ui.error(f"No he podido planificarlo: {exc}")
                    return None
            if planner:
                agent.log(goal, f"Delegated plan draft to {planner.name}", [planner.name], "ok", planner.name,
                          delegate.tokens(goal) + 2000)
        _show_plan(plan, "Plan propuesto" if not keep else f"Plan rehecho desde el paso {keep + 1}")
        choice = ui.ask("¿Te vale?  s = sí · e = cambiar algo (añadir, quitar, reasignar) · n = descartar", "n",
                         options=[("s", "Sí"), ("e", "Cambiar algo"), ("n", "Descartar")])
        if choice in YES:
            return plan
        if choice in ("e", "editar"):
            feedback = ui.ask("¿Qué cambio?")
            if feedback:
                continue
        return None
    ui.warn("Demasiadas vueltas: lo dejo aquí. Pídemelo de nuevo con más detalle.")
    return None



def plan_flow(goal: str, planner_name: str | None, session: agent.Session) -> str | None:
    """«planifica X»: analysis → steps with owner and guide → owner's yes → step by step, each with its own yes."""
    if not ui.interactive():
        ui.warn("Planificar necesita tu confirmación: pídemelo en el chat de Kibo.")
        return None
    planner = executors.get(planner_name)
    if planner and (not planner.automatic or not planner.available() or delegate.budget_left() <= 0):
        ui.warn(f"{planner.label} no puede planificar ahora; lo planifico yo en local.")
        planner = None
    if not planner:
        from .router import Route
        choice = agent.choose_profile(Route("plan", "complex", False, []))
        ui.info(f"Planifico con {choice.profile.label}." + (f" {choice.note}" if choice.note else ""))
    files, folder = _folder_files(goal, session)
    try:  # privacy gate + the vault excerpts that matter for this goal
        ctx = delegate.build_briefing(goal, files=files, folder=folder)
    except Exception as exc:  # noqa: BLE001
        ui.error(f"No planifico: {exc}")
        return None
    context = "\n".join(ctx.excerpts) + (f"\nArchivos de «{folder}»:\n{files}" if files else "")
    plan = _review_plan(goal, None, planner, context=context)
    if plan is None:
        ui.info("Descartado, no he guardado nada.")
        return None
    plan.decisions.append(f"{delegate.today_str()}: plan aprobado en la terminal")
    rel = plans.save(plan)
    agent.log(goal, f"Plan with {len(plan.steps)} steps approved and saved to {rel}", ["plan"], "ok", proposal=rel)
    ui.ok(f"Guardado en {ui.human(rel)}. Ahora paso a paso: nada sale sin tu sí.")
    return run_plan(plan, session, planner)


def resume_plan(session: agent.Session) -> str | None:
    """`/plan` alone: pick up the latest plan with steps left."""
    open_ = plans.pending()
    if not open_:
        ui.info("No hay planes pendientes. Pídeme uno: «planifica …».")
        return None
    rel = open_[0]
    if len(open_) > 1:
        for k, r in enumerate(open_[:9], 1):
            ui.say(f"  {k}. {ui.human(r)}")
        k = ui.ask("¿Cuál retomo?  (número, por defecto 1)", "1")
        rel = open_[int(k) - 1] if k.isdigit() and 1 <= int(k) <= len(open_[:9]) else rel
    plan = plans.load(rel)
    _show_plan(plan, "Plan pendiente")
    choice = ui.ask("s = seguir · e = cambiar lo que falta · n = dejarlo como está · x = descartar lo que falta", "s",
                     options=[("s", "Seguir"), ("e", "Cambiar lo que falta"), ("n", "Dejarlo como está"),
                              ("x", "Descartar lo que falta")])
    if choice == "x":
        for i in plans.pending_steps(plan):
            plans.decide(plan, i, "rejected", why="descartado en la terminal")
        ui.info("Plan cerrado.")
        return None
    if choice in ("e", "editar"):
        keep = (plans.pending_steps(plan) or [len(plan.steps)])[0]
        new = _review_plan(plan.goal, plan, executors.get(plan.planner), keep, ui.ask("¿Qué cambio?"))
        if new is None:
            return None
        plan = new
        plan.decisions.append(f"{delegate.today_str()}: plan cambiado desde el paso {keep + 1} en la terminal")
        plans.save(plan)
    elif choice not in YES:
        return None
    return run_plan(plan, session, executors.get(plan.planner))


PLAN_FILE_RE = re.compile(r"propuestas/[\w.-]+-plan-[\w.-]+\.md")


def continue_plan(rel: str, session: agent.Session) -> str | None:
    """«Hacer este paso» in Planes: that plan's next step, already approved by the click; later ones still ask."""
    if not (VAULT / rel).is_file():
        ui.warn("Ese plan ya no existe.")
        return None
    plan = plans.load(rel)
    left = plans.pending_steps(plan)
    if not left:
        ui.info("A ese plan no le quedan pasos.")
        return None
    return run_plan(plan, session, executors.get(plan.planner), approved=left[0])


def _run_step(plan, i: int, session: agent.Session) -> tuple[str | None, str]:
    """(answer or None, error) for step i, sent to its owner; records the outcome in the note."""
    s = plan.steps[i]
    text = plans.task(s)
    if s.owner == plans.LOCAL:
        out = handle_one(text + LOCAL_PART, session, None, local_only=True)
        if not out:
            return None, "Kibo no ha dado respuesta en local"
        plans.decide(plan, i, "done", out[:plans.RESULT_CHARS], why="aprobado, hecho en local")
        return out, ""
    ex = executors.get(s.owner)
    if ex is None:
        return None, f"{s.owner} no está configurado en kibo.toml"
    try:
        brief = plans.briefing(plan, i, *_folder_files(text, session))
    except Exception as exc:  # noqa: BLE001 - privacy gate
        return None, f"briefing no enviado: {exc}"
    if not ex.automatic:
        manual_prompt(ex, text, brief=brief)
        plans.decide(plan, i, "manual", why=f"aprobado, briefing preparado para {ex.label}")
        return "", ""
    if not ex.available():
        return None, f"{ex.label} no está instalado o está desactivado"
    if delegate.budget_left() <= 0:
        return None, f"no quedan consultas a {ex.label} hoy"
    out = _external_answer(ex, text, brief, "plan")
    if out is None:
        return None, f"{ex.label} no ha respondido"
    plans.decide(plan, i, "done", out[:plans.RESULT_CHARS], delegate.result_path(text), f"aprobado, hecho por {ex.label}")
    return out, ""


def run_plan(plan, session: agent.Session, planner=None, approved: int | None = None) -> str | None:
    """Ask for each pending step in order; a failed step can trigger a replan of what is left.
    `approved`: a step the owner already said yes to (its button in Planes), run without asking again."""
    i = 0
    while i < len(plan.steps):
        s = plan.steps[i]
        if s.status not in ("pending", "failed"):
            i += 1
            continue
        who = plans.label(s.owner)
        ui.step(i + 1, len(plan.steps), f"{s.title} → {who}")
        ui.say(f"      [dim]{s.guide}[/]")
        if s.owner == plans.OWNER:
            ui.info("Esto te toca a ti: lo dejo apuntado en el plan.")
            plans.decide(plan, i, "owner", why="asignado al owner")
            i += 1
            continue
        missing = [str(d) for d in s.depends_on if plan.steps[d - 1].status != "done"]
        if missing:
            ui.warn(f"Depende del paso {', '.join(missing)}, que no está hecho.")
        verb = "¿Lo hago?" if s.owner == plans.LOCAL else f"¿Se lo paso a {who}?"
        extra = "" if s.owner == plans.LOCAL else " · v = ver briefing"
        if i == approved:  # its button in Planes was the yes (once: a replanned step asks again)
            approved, choice = None, "s"
        else:
            while True:
                choice = ui.ask(f"{verb}  s = sí · n = no{extra} · p = parar aquí", "n", options=[
                    ("s", "Sí"), ("n", "No"), *([("v", "Ver briefing")] if extra else []), ("p", "Parar aquí")])
                if choice != "v" or s.owner == plans.LOCAL:
                    break
                try:
                    ui.say(plans.briefing(plan, i, *_folder_files(plans.task(s), session)).text, "dim", (1, 4))
                except Exception as exc:  # noqa: BLE001
                    ui.error(f"No hay briefing: {exc}")
        if choice == "p":
            break
        if choice not in YES:
            plans.decide(plan, i, "rejected", why="no aprobado en la terminal")
            i += 1
            continue
        out, err = _run_step(plan, i, session)
        if out is not None:
            session.remember(plans.task(s), out)
            i += 1
            continue
        plans.decide(plan, i, "failed", err, why=f"falló: {err}")
        ui.error(f"El paso {i + 1} ha fallado: {err}")
        choice = ui.ask("r = replanificar lo que queda · c = seguir con el siguiente · p = parar", "p",
                         options=[("r", "Replanificar"), ("c", "Seguir con el siguiente"), ("p", "Parar")])
        if choice == "r":
            new = _review_plan(plan.goal, plan, planner, i,
                               f"El paso {i + 1} «{s.title}» falló ({err}). Rehaz los pasos que faltan teniéndolo en cuenta.")
            if new is not None:
                plan = new
                plan.decisions.append(f"{delegate.today_str()}: replanificado desde el paso {i + 1} tras un fallo")
                plans.save(plan)
                continue
        if choice == "c":
            i += 1
            continue
        break
    left = plans.pending_steps(plan)
    done = sum(1 for s in plan.steps if s.status == "done")
    ui.ok(f"Plan: {done}/{len(plan.steps)} pasos hechos." + (" Lo retomas con /plan." if left else " Terminado."))
    return f"Plan «{plan.goal}»: {done}/{len(plan.steps)} pasos hechos ({ui.human(plan.file)})."


def handle(text: str, session: agent.Session, forced: str | None, force_skill: str | None = None) -> str | None:
    """Split into steps (deterministic), then plan and run each one with only the tools it needs."""
    lang.set_for(text)  # answer in the language the owner used (default: kibo.toml)
    asked = plans.parse(text)
    if asked:  # «planifica X»: analysis, steps, owners and briefings; the owner approves each step
        return plan_flow(*asked, session)
    name, task = explicit_executor(text)
    ex = executors.get(name)
    if ex and ex.automatic:  # "pídele a Claude que…": the owner already said yes, no extra question
        analysis = ""
        if local_first(text):  # «analízalo tú primero y luego pídele a Claude…»: my part first, then Claude's
            ui.info(f"Primero lo analizo yo; después se lo paso a {ex.label} con mi análisis.")
            analysis = handle_one(text + LOCAL_PART, session, None, local_only=True) or ""
            session.remember(text, analysis)
        out = ask_external(ex, task, session, kind="explicit", analysis=analysis)
        if out is not None:
            session.remember(text, out)
            return out
        ui.info("Lo hago en local.")
    elif ex:  # a web chat without CLI: the prompt, ready to paste
        manual_prompt(ex, task, session)
        return None
    steps = split_steps(text)
    out = None
    for i, sub in enumerate(steps, 1):
        if len(steps) > 1:
            ui.step(i, len(steps), sub)
        out = handle_one(sub, session, forced, allow_npu=len(steps) == 1, force_skill=force_skill)
        session.remember(sub, out)
    return out


def _folder_files(text: str, session: agent.Session | None) -> tuple[str, str]:
    """(material, folder name) when the request is about the open folder: read locally, sent in the briefing."""
    if not session or not session.folder:
        return "", ""
    from . import core
    if not core.about_folder(text, session):
        return "", ""
    files = core.gather(text, session)
    if files:
        ui.info(f"📁 Le paso lo que he leído en {session.folder.ws.root.name} (~{len(files) // 4} tokens).")
    return files, session.folder.ws.root.name


def manual_prompt(ex: "executors.Executor", text: str, session: agent.Session | None = None, brief=None) -> None:
    """An AI without CLI (ChatGPT, Gemini… on the web): show the briefing, copy it; the answer comes back via raw/inbox."""
    if brief is None:
        try:
            files, folder = _folder_files(text, session)
            brief = delegate.build_briefing(text, "explicit", _history(text, session), files, folder)
        except Exception as exc:  # noqa: BLE001 - privacy gate
            ui.error(f"No preparo el briefing: {exc}")
            return
    path = delegate.write_manual(brief, ex.name)
    ui.panel(brief.text, f"[bold]Prompt para {ex.label}[/]",
             subtitle=f"[dim]~{brief.tokens_est} tokens · nada privado[/]")
    copied = _copy(brief.text)
    ui.ok((f"Copiado al portapapeles: pégalo en {ex.label}. " if copied else f"Pégalo en {ex.label}. ")
          + "Si quieres que lo guarde en tus notas, deja su respuesta en raw/inbox/ y la proceso esta noche.")
    agent.log(text, f"Prepared manual briefing for {ex.name} at {path}", ["briefing"], "ok", f"{ex.name}-manual",
              brief.tokens_est)


def _copy(text: str) -> bool:
    import shutil
    for cmd in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            return subprocess.run(cmd, input=text, text=True, capture_output=True).returncode == 0
    return False


def _history(text: str, session: agent.Session | None) -> str:
    """Earlier turns go to an external AI only when the request seems to refer to them (saves tokens)."""
    return session.transcript(delegate.HISTORY_CHARS) if session and session.follow_up(text) else ""


def _external_answer(ex: "executors.Executor", text: str, brief, why: str) -> str | None:
    out, err, usage = None, None, None
    with ui.Timer() as t, ui.thinking(f"{ex.label} está pensando…"):
        try:
            out, usage = delegate.run_executor(ex, brief)
        except Exception as exc:  # noqa: BLE001
            err = exc
    if out is None:
        ui.error(f"{ex.label} no ha respondido: {err}")
        agent.log(text, f"{ex.name} ({why}) failed: {err}", [ex.name], "failed", ex.name, brief.tokens_est)
        return None
    rel = delegate.file_result(text, out, ex.name)
    agent.log(text, f"Answered by {ex.name} ({why}); filed in {rel}", [ex.name], "ok", ex.name, usage.tokens)
    calls, toks = delegate.executor_today(ex.name)
    cost = (f" · ≈ {usage.cost_usd:.2f} $ a precio de API" + (f" (en tu {ex.plan} no se cobra aparte)" if ex.plan else "")
            if usage.cost_usd else "")
    ui.answer(out, ex.name, t.seconds, changes=[f"+{rel}"], extra=usage.short(),
              trace=[f"{why} · {usage.model} · {usage.tokens} tokens ({usage.output} de salida){cost}",
                     f"hoy: {calls} consultas a {ex.label}, {toks / 1000:.1f}k tokens"])
    return out


LOCAL_PART = ("\n\n(Haz solo tu parte: el análisis o la propuesta que te pido. No redactes un prompt para otra "
              "IA ni preguntes si lo envías: Kibo se lo pasa después con tu análisis.)")


def ask_external(ex: "executors.Executor", text: str, session: agent.Session | None = None,
                 kind: str = "general", analysis: str = "") -> str | None:
    """The owner picked this AI: send straight away (no extra question), within the daily budget."""
    if not ex.available():
        ui.warn(f"{ex.label} no está instalado o está desactivado en kibo.toml. Respondo en local.")
        return None
    if delegate.budget_left() <= 0:
        ui.warn(f"Hoy ya no quedan consultas externas (límite {delegate.MAX_DELEGATIONS_PER_DAY}). Respondo en local.")
        return None
    try:
        files, folder = _folder_files(text, session)
        brief = delegate.build_briefing(text, kind, "" if analysis else _history(text, session), files, folder,
                                        analysis)
    except Exception as exc:  # noqa: BLE001 - privacy gate
        ui.error(f"No lo envío a {ex.label}: {exc}")
        return None
    return _external_answer(ex, text, brief, "elegido por ti")


def handle_one(text: str, session: agent.Session, forced: str | None, allow_npu: bool = True,
               local_only: bool = False, force_skill: str | None = None) -> str | None:
    r = route(text, force_skill)
    if local_only:  # Kibo's own part of a «tú primero, luego Claude» request: never offer to delegate it
        r.delegate = False
    if r.skill == "create-skill":
        create_skill_flow(text)
        return None
    if not force_skill and (name := skill_to_edit(text)) is not None:
        edit_skill_flow(name, text, session)
        return None
    if r.skill == "save-chat":
        return save_chat_flow(text, session)
    if r.skill == "query-vault" and SKILLS_Q.search(text) and len(text.split()) <= 12:
        return list_skills_flow()
    ext = executors.get(forced)
    from . import core
    if (r.skill == "query-vault" and not ext and session.folder is None and session.files_dir
            and core.wants_write(text, session.doc_folder)):  # «créame un Word» in the app's chat (2026-12-05)
        return core.document_in_chat(text, session, forced)
    if r.skill == "query-vault" and not ext and core.about_folder(text, session):  # about the open folder
        if ui.settings["details"]:
            ui.info(f"📁 Miro la carpeta: {session.folder.last_reason}")
        if forced == "npu":
            ui.info("Apple Intelligence no puede mirar archivos: uso un modelo local.")
        return core.answer_one(text, session, forced)
    session.core_msgs = None  # what the folder run read is stale after a different kind of turn
    if r.delegate and ext:
        out = ask_external(ext, text, session, "code")
        if out is not None:
            return out
    if r.delegate:
        return offer_delegation(text, "code", session)
    if (ext or forced == "npu") and r.skill != "query-vault":
        ui.info(f"{ext.label if ext else 'Apple Intelligence'} no puede escribir en tus notas: "
                "para esto decido yo el modelo.")
        forced, ext = None, None
    why_web = ""
    if not ext and r.skill == "query-vault" and delegate.web_enabled():
        why_web = wants_web(text) or ("sigues hablando de algo actual" if session.last_web and
                                      session.follow_up(text) and not NO_WEB_RE.search(text) else "")
    elif not ext and planner.uses_web(r.skill) and delegate.web_enabled() and not NO_WEB_RE.search(text):
        why_web = f"la skill {r.skill} puede buscar en internet"
    elif not ext and r.skill == "query-vault" and LINK_RE.search(text):
        ui.info("Buscar en internet está desactivado en Ajustes: no abro el enlace.")
    elif not ext and r.skill == "query-vault" and wants_web(text):
        ui.warn("Buscar en internet está desactivado en Ajustes: respondo con lo que sé y puede no estar al día.")
        r.no_web = "buscar en internet está desactivado"
    session.last_web = bool(why_web)
    if why_web:
        from . import web
        with ui.thinking("Leyendo el enlace…" if why_web == "has pegado un enlace" else "Buscando en internet…"):
            q0, a0 = session.turns[-1] if session.turns else ("", "")
            if own := skills_mod.web_query(r.skill, text):  # a skill searches what it is about, alone
                r.web = web.context(own)
            else:
                r.web = web.context(text, q0, session.follow_up(text), a0)
        if r.web:
            r.reasons.append(f"internet ({why_web}): {len(r.web.urls)} resultados para «{r.web.query}»")
            if web.last_error:  # a pasted link that could not be read
                ui.warn(f"No he podido leer {web.last_error}: te lo digo en vez de inventar lo que pone.")
        else:  # never answer a current-events question from memory without saying so
            ui.warn(f"No he podido buscar en internet ({web.last_error}): respondo con lo que sé y puede no "
                    "estar al día. Prueba otra vez o pídeselo a Claude.")
            r.reasons.append(f"internet falló: {web.last_error}")
            r.no_web = f"la búsqueda falló ({web.last_error})"
    if ext:
        out = ask_external(ext, text, session)
        if out is not None:
            return out
        forced = None
    if forced == "npu":
        with ui.Timer() as tn, ui.thinking("Pensando…"):
            try:
                out = npu.answer_free(text, r.web.block if r.web else "",
                                     session.transcript(2000) if session.follow_up(text) else "")
            except Exception as exc:  # noqa: BLE001
                out = None
                ui.error(f"El modelo de Apple no está disponible: {exc}")
        if out:
            from . import web
            out, _ = web.keep_real_links(out, text + (r.web.block if r.web else "") + session.transcript(4000))
            ui.answer(out, "npu", tn.seconds, bad=agent.bad_links(out), trace=["elegido por ti", *r.reasons],
                      urls=r.web.urls if r.web else None, extra="🌐 internet" if r.web else "")
            agent.log(text, "Answered on the Neural Engine (chosen by owner)", ["afm"])
            return out
        forced = None
    with ui.Timer() as t:
        plan = None
        if r.skill == "query-vault" and not forced:
            with ui.thinking("Pensando…"):
                plan = planner.plan(text)
            if plan and plan.weight == "complex" and r.weight == "routine":
                r.weight = "complex"
                r.reasons.append("npu: complex")
        if r.skill == "query-vault":
            r.tools = []  # notes are retrieved up front (agent.with_notes): one direct answer, no tool loops
        else:
            r.tools = planner.allowed(r.skill, planner.tools_for(r.skill))
        npu_answer = None
        about_owner = bool(agent.FIRST_PERSON.search(text))  # the Apple model mixes up "tienes"/"tengo"
        follow = session.follow_up(text)  # refers to earlier turns: needs the model that sees them
        if follow:
            r.reasons.append("sigue la conversación")
        if (allow_npu and r.skill == "query-vault" and r.weight == "routine" and not forced and not about_owner
                and not r.no_vault and not r.think and not r.web and not r.no_web and not follow):
            with ui.thinking("Pensando…"):
                npu_answer, _ = npu.answer_from_vault(text)
    if npu_answer:
        bad = agent.bad_links(npu_answer)
        ui.answer(npu_answer, "npu", t.seconds,
                  warnings=[f"{len(bad)} cita(s) no existen en tus notas"] if bad else None,
                  trace=["Neural Engine (modelo de Apple), sin cargar modelo en RAM", *r.reasons])
        agent.log(text, "Answered on the Neural Engine (Apple on-device model, read-only RAG)", ["afm", "rag"])
        return npu_answer
    choice = agent.choose_profile(r, forced)
    if choice.note:
        ui.info(choice.note)
    loading = (server.current() or {}).get("profile") != choice.profile.name
    label = ui.MODEL_LABEL.get(choice.profile.name, choice.profile.name)
    trace = [f"skill: {r.skill} · {r.weight} · herramientas: {', '.join(r.tools) or 'ninguna (notas ya buscadas)'}",
             *r.reasons]
    res, err = None, None
    busy_msg = "Razonando… (puede tardar un par de minutos)" if r.think else "Pensando…"
    with ui.Timer() as t2, ui.thinking(f"Cargando {label}…" if loading else busy_msg) as st:
        try:
            if loading:
                server.ensure(choice.profile)
                st.update(f"[dim]{busy_msg}[/]")
            res = agent.run(text, r, choice, session)
        except Exception as exc:  # noqa: BLE001
            err = exc
    if res:
        warnings = []
        if re.search(r"\bapruebe\b|\bla apruebo\b|apruebo yo", res.answer, re.I):
            warnings.append("Recuerda: solo tú puedes aprobar propuestas.")
        ui.answer(res.answer, choice.profile.name, t.seconds + t2.seconds, res.changes, warnings, trace,
                  bad=res.bad_links, urls=r.web.urls if r.web else None,
                  extra="🌐 internet" if r.web else "")
        agent.log(text, f"Answered locally ({choice.profile.name}, skill {r.skill})", res.tools or ["none"])
    else:
        ui.error(f"No he podido terminarlo con {label}: {str(err).splitlines()[0][:200]}")
        changes = getattr(err, "changes", [])
        if changes:
            ui.info(ui.changes_line(changes) + " antes del fallo (/fuentes para verlos)")
            ui.last.changes = changes
        agent.log(text, f"Local run failed on {choice.profile.name}: {err}", [], "failed")
    if not local_only and r.skill == "query-vault" and delegate.should_escalate(res.answer if res else None,
                                                                                res is None):
        return offer_delegation(text, "general", session)
    return res.answer if res else None


def voice_turn(session: agent.Session, forced: str | None, confirm=None) -> None:
    """Spoken turn: record → transcribe on the Neural Engine → owner confirms, edits or keeps talking."""
    from . import voice
    import mcp_server as vault
    voice.stop_speaking()
    text = ""
    while True:
        try:
            got = voice.capture(status=ui.thinking)
        except voice.MicError as exc:
            ui.warn(str(exc))
            got = None
        except KeyboardInterrupt:
            got = None
        except Exception as exc:  # noqa: BLE001
            ui.error(f"La voz ha fallado: {exc}")
            got = None
        voice.flush_input()
        if got:
            text = f"{text} {got}".strip()
        if not text:
            ui.info("No he entendido nada. Prueba otra vez (Ctrl+R).")
            return
        if not confirm:
            ui.say(f"  [dim]🎙[/] [italic]{text}[/]")
            break
        ui.info("Enter enviar · Ctrl+R seguir hablando · edita si quieres · Esc cancelar")
        try:
            action, text = confirm(text)
        except (KeyboardInterrupt, EOFError):
            action = "cancel"
        if action == "more":
            continue
        if action == "cancel" or not text.strip():
            ui.info("Descartado.")
            return
        break
    got = text.strip()
    text, kind = got, voice.classify(got)
    rel = voice.save_dictation(text, kind)
    link = f"[[{rel[:-3]}]]"
    if kind == "note":
        vault.append_kibo_log(f"Nota dictada {link}: {text[:140]}")
        agent.log(f"[voz] {text[:150]}", f"Saved dictated note {rel}", ["voice"])
        ui.ok("Nota guardada. La paso a tus notas en el cierre de esta noche.")
        return
    vault.append_kibo_log(f"Petición por voz {link}: {text[:140]}")
    with server.model_lock():
        out = handle(text, session, forced)
    if out and ui.settings["speak"]:
        voice.speak(out)


def mention(text: str, default: str | None) -> tuple[str | None, str]:
    """'@claude …', '@gemma …' picks the model for this message only (names come from kibo.toml)."""
    m = re.match(r"\s*@([\w.-]+)\s*", text)
    key = m.group(1).lower() if m else ""
    return (ui.MODEL_FORCE[key], text[m.end():]) if key in ui.MODEL_FORCE else (default, text)


def _stop_voice() -> None:
    from . import voice
    voice.stop_speaking()


def commands_app(folder, with_skills: bool = True) -> dict[str, str]:
    """Slash commands that make sense in the app: the terminal-only ones are out, folder ones in when there is a folder."""
    cmds = {k: v for k, v in ui.COMMANDS.items() if k not in ("/salir", "/ayuda", "/limpiar", "/modelo")}
    if folder:
        from . import core
        cmds = {**core.COMMANDS, **cmds}
    if not with_skills:
        return cmds
    return {**{f"/{n}": t for n, t in skills_mod.slash_names().items() if f"/{n}" not in cmds}, **cmds}


# import-time snapshot without a folder and without skills (no vault read at import);
# call commands_app(folder) for the live menu, which adds the skills
COMMANDS_APP = commands_app(None, with_skills=False)


def run_line(text: str, session: agent.Session, folder, confirm=None) -> agent.Session:
    """One line from the owner: a /command or a turn. Returns the session (a new one after /nuevo).
    Shared by the terminal chat and the app; /salir, /ayuda, /limpiar and the /modelo picker stay terminal-only."""
    cmd, _, rest = text.partition(" ")
    if cmd == "/estado":
        status()
    elif cmd == "/fuentes":
        ui.show_sources()
    elif cmd == "/detalles":
        ui.settings["details"] = not ui.settings["details"]
        ui.info("Mostraré cómo decido." if ui.settings["details"] else "Detalles ocultos.")
    elif cmd == "/hablar":
        ui.settings["speak"] = not ui.settings["speak"]
        if not ui.settings["speak"]:
            _stop_voice()
        ui.info("🔊 Leeré las respuestas en voz alta (Ctrl+T o /hablar para quitarlo, /callar corta la actual)."
                if ui.settings["speak"] else "🔇 Dejo de leer en voz alta.")
    elif cmd == "/modelo" and rest.strip().lower() in ui.MODELS:
        ui.set_model(rest.strip().lower())
    elif cmd == "/callar":
        _stop_voice()
    elif cmd == "/nuevo":
        session = agent.Session(folder=folder, files_dir=session.files_dir)
        ui.info("Conversación nueva: lo de antes ya no lo tengo en cuenta (tus notas siguen ahí).")
    elif cmd == "/contexto" and folder:
        ui.say(folder.overview, "dim", (1, 2))
    elif cmd == "/deshacer" and (folder or session.doc_folder):
        from . import edits
        where = folder or session.doc_folder  # in the app's chat: the documents Kibo made there
        done = edits.undo(where.ws)
        if done:
            ui.ok("Deshecho: " + ", ".join(("quitado " if d[0] == "-" else "restaurado ") + d[1:] for d in done))
            ui.changes(["=" + d[1:] for d in done])  # "=": back as it was, the app's file tree drops its mark
            agent.log("/deshacer", f"Undid file changes in {where.ws.root.name}: {', '.join(done)}", ["undo"])
        else:
            ui.info("No hay cambios míos que deshacer en esta carpeta.")
    elif cmd == "/arbol" and folder:
        from . import core
        try:
            ui.say(folder.ws.tree(rest.strip() or ".", 3), pad=(1, 2))
        except core.Refused as exc:
            ui.warn(str(exc))
    elif cmd == "/voz":
        ui.info("Habla; se corta solo al callar. Luego podrás corregir el texto antes de enviarlo.")
        voice_turn(session, ui.MODEL_FORCE[ui.settings["model"]], confirm=confirm)
    elif cmd == "/plan":
        with server.model_lock():
            rel = rest.strip()
            out = (continue_plan(rel, session) if PLAN_FILE_RE.fullmatch(rel)
                   else plan_flow(rel, None, session) if rel else resume_plan(session))
        session.remember(text, out)
    elif cmd in ("/mal", "/bien"):
        feedback(rest, "negative" if cmd == "/mal" else "positive")
    elif cmd == "/skills":
        from . import skills
        done = skills.install_checked()
        if done:
            ui.ok(f"Instaladas: {', '.join(ui.human(d) for d in done)}")
        else:
            ui.info("No hay candidatas marcadas.")
    elif cmd.startswith("/") and cmd[1:] in (names := skills_mod.slash_names()):
        mode = ui.MODEL_FORCE[ui.settings["model"]]
        with server.model_lock():
            handle(rest.strip() or f"Usa la skill «{names[cmd[1:]]}».", session, mode, force_skill=cmd[1:])
    elif cmd.startswith("/"):
        ui.warn(f"No conozco {cmd}. Pulsa / para ver los comandos.")
    else:
        mode, text = mention(text, ui.MODEL_FORCE[ui.settings["model"]])
        with server.model_lock():
            out = handle(text, session, mode)
        if out and ui.settings["speak"] and ui._sink is None:  # the app speaks what it saved (any route)
            from . import voice
            voice.speak(out)
    return session


def chat(forced: str | None, folder=None) -> int:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.formatted_text import HTML
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.styles import Style

    class Slash(Completer):
        def get_completions(self, document, complete_event):
            word = document.text_before_cursor
            if not word.startswith("/") or " " in word:
                return
            for cmd, desc in ui.COMMANDS.items():
                if cmd.startswith(word):
                    yield Completion(cmd, start_position=-len(word), display_meta=desc)

    kb = KeyBindings()

    @kb.add("c-r")
    def _(event):
        event.app.exit(result="/voz")

    @kb.add("c-t")
    def _(event):
        event.app.exit(result="/hablar")

    ckb = KeyBindings()  # the voice confirmation line

    @ckb.add("c-r")
    def _(event):
        event.app.exit(result=("more", event.app.current_buffer.text))

    @ckb.add("escape", eager=True)
    def _(event):
        event.app.exit(result=("cancel", ""))

    @ckb.add("enter")
    def _(event):
        event.app.exit(result=("send", event.app.current_buffer.text))

    state = {"free": memory.available_gb()}
    if folder:
        from . import core
        ui.COMMANDS = {**core.COMMANDS, **ui.COMMANDS}
        ui.settings["folder"] = folder.ws.root.name

    def toolbar():
        return HTML(f"<style fg='#888888'>{ui.toolbar_text(server.current(), state['free'])}</style>")

    style = Style.from_dict({"prompt": f"{ui.ACCENT} bold", "bottom-toolbar": "noreverse bg:default",
                             "completion-menu.completion": "bg:#2b2b2b #dddddd",
                             "completion-menu.completion.current": f"bg:{ui.ACCENT} #000000",
                             "completion-menu.meta.completion": "bg:#2b2b2b #888888"})
    (VAULT / ".kibo").mkdir(exist_ok=True)
    ps = PromptSession(history=FileHistory(str(VAULT / ".kibo" / "history")), completer=Slash(),
                       complete_while_typing=True, key_bindings=kb, bottom_toolbar=toolbar, style=style)
    cps = PromptSession(key_bindings=ckb, style=style, bottom_toolbar=toolbar)

    def confirm(text):
        return cps.prompt([("class:prompt", "🎙 › ")], default=text)

    if forced:
        ui.settings["model"] = next((k for k, v in ui.MODEL_FORCE.items() if v == forced), "auto")
    cur = server.current()
    ui.welcome(npu.available(), ui.MODEL_LABEL.get(cur["profile"]) if cur else None, state["free"],
               folder=(folder.ws.root.name, folder.summary()) if folder else None)
    session = agent.Session(folder=folder)
    words = {"ayuda": "/ayuda", "estado": "/estado", "voz": "/voz", "salir": "/salir", "fuentes": "/fuentes"}
    while True:
        state["free"] = memory.available_gb()
        try:
            text = ps.prompt([("class:prompt", "\n› ")]).strip()
        except KeyboardInterrupt:  # Ctrl+C at the prompt also silences Kibo's voice
            _stop_voice()
            continue
        except EOFError:
            break
        if not text:
            continue
        _stop_voice()
        text = words.get(text.lower(), text)
        cmd, _, rest = text.partition(" ")
        if cmd in ("/salir", "/exit", "/quit"):
            break
        try:  # Ctrl+C cancels whatever Kibo is doing (answer, voice, reading aloud) and comes back here
            if cmd == "/ayuda":
                ui.help_screen()
            elif cmd == "/limpiar":
                ui.clear()
            elif cmd == "/modelo" and rest.strip().lower() not in ui.MODELS:
                ui.pick_model()
            else:
                session = run_line(text, session, folder, confirm)
        except KeyboardInterrupt:
            _stop_voice()
            ui.say("")
            ui.info("Cancelado. (Ctrl+C corta lo que esté haciendo; Ctrl+D o /salir para cerrar Kibo)")
    _stop_voice()
    ui.info("Hasta luego.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="kibo", description="Kibo, tu jefe de obra local.")
    ap.add_argument("texto", nargs="*")
    ap.add_argument("--perfil", choices=list(PROFILES))
    ap.add_argument("--estado", action="store_true")
    ap.add_argument("--parar", action="store_true")
    ap.add_argument("--consolidar", action="store_true", help="consolidación de memoria (cierre del día)")
    ap.add_argument("--skills", action="store_true", help="instala las skills candidatas que marcaste en Obsidian")
    ap.add_argument("--dataset", action="store_true", help="exporta trayectorias a dataset de fine-tuning")
    ap.add_argument("--entrenar", nargs="?", const="planner", choices=["planner", "diario"],
                    help="entrena un adaptador LoRA (planner: especialista Qwen3-4B; diario: 9B)")
    ap.add_argument("--forzar", action="store_true", help="con --entrenar: entrena aunque haya pocos datos")
    ap.add_argument("--iters", type=int, help="con --entrenar: iteraciones")
    ap.add_argument("--comparar", metavar="ADAPTADOR", help="compara modelo base vs adaptador")
    ap.add_argument("--voz", action="store_true", help="dicta la petición o una nota (nota/apunta …)")
    ap.add_argument("--hablar", action="store_true", help="lee las respuestas en voz alta")
    ap.add_argument("--mal", metavar="TEXTO", help="corrige la última respuesta de Kibo (feedback negativo)")
    ap.add_argument("--bien", metavar="TEXTO", help="feedback positivo sobre la última respuesta")
    args = ap.parse_args()
    ui.settings["speak"] = args.hablar
    if args.estado:
        status()
        return 0
    if args.skills:
        from . import skills
        done = skills.install_checked()
        if done:
            ui.ok(f"Instaladas: {', '.join(done)}")
        else:
            ui.info("No hay candidatas marcadas.")
        return 0
    if args.dataset or args.entrenar or args.comparar:
        from . import finetune
        if args.dataset:
            res = {"planner": finetune.export_planner(), "diario": finetune.export()}
        elif args.entrenar:
            with server.model_lock():
                res = finetune.train(force=args.forzar, iters=args.iters, target=args.entrenar)
        else:
            with server.model_lock():
                res = finetune.compare(args.comparar)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if args.mal or args.bien:
        feedback(args.mal or args.bien, "negative" if args.mal else "positive")
        return 0
    if args.consolidar:
        from . import consolidate
        with server.model_lock():
            return consolidate.main()
    if args.parar:
        if not server.current():
            ui.info("No hay ningún modelo cargado.")
        elif server.stop_if_free():
            ui.ok("Modelo descargado, memoria liberada.")
        else:  # 2026-12-05: it unloaded the model in the middle of another Kibo's answer
            ui.warn("Otro Kibo está respondiendo con el modelo; no lo descargo para no cortarlo. "
                    "Prueba cuando termine.")
            return 1
        return 0
    try:  # candidates the owner ticked in Obsidian get installed on the next run
        from . import skills as _skills
        for rel in _skills.install_checked():
            ui.ok(f"Skill instalada desde tus candidatas: {ui.human(rel)}")
    except Exception as exc:  # noqa: BLE001
        ui.warn(f"No pude revisar las skills candidatas: {exc}")
    from . import core
    folder = core.here()  # started inside a folder: Kibo Core works on it (like `claude`)
    session = agent.Session(folder=folder)
    if args.voz:
        voice_turn(session, args.perfil)
        if ui.settings["speak"]:
            from . import voice
            voice.wait_speaking()
        return 0
    if args.texto:
        mode, text = mention(" ".join(args.texto), args.perfil)
        with server.model_lock():
            out = handle(text, session, mode)
        if out and ui.settings["speak"] and ui._sink is None:  # the app speaks what it saved (any route)
            from . import voice
            voice.speak(out)
            voice.wait_speaking()
        return 0
    if not sys.stdin.isatty():
        ui.error("El chat necesita una terminal interactiva. Usa kibo \"tu pregunta\".")
        return 1
    return chat(args.perfil, folder=folder)


if __name__ == "__main__":
    sys.exit(main())
