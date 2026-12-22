"""«planifica X»: a plan with steps and owners, run as a checklist in the chat after one «Empezar» (2026-12-06)."""

import pytest

from kibo import executors, plans, ui
from kibo.plans import PlanDraft, PlanStep


def _step(title, owner="local", code=False, deps=(), **kw):
    return PlanStep(title=title, guide=f"guía de {title}", owner=owner, why="w", done_when="d", touches_code=code,
                    depends_on=list(deps), **kw)


def _plan(*steps, goal="migrar la app a Postgres"):
    return PlanDraft(goal=goal, analysis="Hay que mover los datos y cambiar la config.", steps=list(steps))


@pytest.fixture(autouse=True)
def _claude_installed(monkeypatch):
    monkeypatch.setattr(executors, "default", lambda: executors.get("claude"))


@pytest.mark.parametrize("q, goal, who", [
    ("planifica la migración de la app a Postgres", "la migración de la app a Postgres", None),
    ("Planifica con Claude: el refactor del router", "el refactor del router", "claude"),
    ("hazme un plan para aprender Rust con claude", "aprender Rust", "claude"),
    ("kibo, prepara un plan de estudio para el examen", "estudio para el examen", None),
    ("ayúdame a planificar el viaje a Japón", "el viaje a Japón", None),
    ("Generame un plan para publicitar la app Kibo", "publicitar la app Kibo", None),   # 2026-12-05: answered in chat
    ("créame un plan de marketing para Kibo", "marketing para Kibo", None),
    ("make a plan to launch Kibo", "launch Kibo", None),
    ("Quiero un planning para publicitar a Kibo", "publicitar a Kibo", None),   # 2026-12-06: answered in chat
    ("hazme un planning de entrenos", "entrenos", None),
])
def test_plan_requests(q, goal, who):
    assert plans.parse(q) == (goal, who)


@pytest.mark.parametrize("q", ["¿qué es la planificación financiera?", "explícame el plan de pensiones",
                               "pídele a claude que planifique el viaje", "planifica",
                               "quiero un plan de pensiones barato"])
def test_not_plan_requests(q):
    assert plans.parse(q) is None


def test_code_never_goes_to_a_local_model():           # design rule
    assert plans.assignee("local", touches_code=True) == "claude"
    assert plans.assignee("Gemma", touches_code=False) == "local"
    assert plans.assignee("owner", False) == plans.OWNER and plans.assignee("Tú", False) == plans.OWNER
    assert plans.assignee("una IA rara", False) == "local"


def test_no_step_limit_and_bad_dependencies_dropped():
    plan = plans.normalize(_plan(*[_step(f"p{i}", deps=[i, i + 5, 0, i - 1]) for i in range(1, 13)]))
    assert len(plan.steps) == 12                          # as many steps as the goal needs
    assert plan.steps[0].depends_on == [] and plan.steps[5].depends_on == [5]


def test_schema_hides_runtime_fields():
    props = PlanDraft.model_json_schema()["$defs"]["PlanStep"]["properties"]
    assert "status" not in props and "touches_code" in props


def test_edit_keeps_resolved_steps(monkeypatch):
    from kibo import skills
    old = _plan(_step("uno", status="done", result="hecho"), _step("dos"))
    seen = []
    monkeypatch.setattr(skills, "local_structured",
                        lambda p, t, max_tokens=0: (seen.append(p), _plan(_step("dos bis", "claude", deps=[1])))[1])
    new = plans.draft(old.goal, "ctx", "añade pruebas", old, keep=1)
    assert [s.title for s in new.steps] == ["uno", "dos bis"] and new.steps[0].status == "done"
    assert new.steps[1].depends_on == [1] and "añade pruebas" in seen[0] and "desde 2" in seen[0]


def test_briefing_carries_the_plan_and_earlier_results():
    plan = _plan(_step("leer el esquema", status="done", result="Tablas: Vino, Pais"),
                 _step("escribir la migración", "claude", code=True, deps=[1]))
    b = plans.briefing(plan, 1)
    assert "GOAL: escribir la migración" in b.text and "Tablas: Vino, Pais" in b.text
    assert "unified diff" in b.text and "step 2 of 2" in b.text


def _terminal(monkeypatch, answers):
    from kibo import __main__ as chat
    it = iter(answers)
    monkeypatch.setattr(ui, "ask", lambda *a, **k: next(it))
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    return chat


def test_one_empezar_then_every_kibo_step_ticked_off_in_order(monkeypatch):
    """2026-12-06: Planes opened a chat per step and stuck. Now: one yes, Kibo does its steps in order, the
    checklist updates after each, each step sees the earlier ones, and the chat keeps the last answer."""
    chat = _terminal(monkeypatch, ["s"])  # «Empezar»; nothing else is asked
    plan = plans.normalize(_plan(_step("reparto de días"), _step("ejercicios"), _step("tabla final"),
                                 goal="rutina de gimnasio"))
    monkeypatch.setattr(plans, "draft", lambda *a, **k: plan)
    monkeypatch.setattr(chat.delegate, "build_briefing", lambda *a, **k: type("B", (), {"excerpts": []})())
    monkeypatch.setattr(chat, "_folder_files", lambda *a: ("", ""))
    shown, answered, asked = [], [], []

    def handle_one(text, session, *a, **k):
        asked.append((text, [q for q, _ in session.turns]))
        ui.answer(f"hecho: {text.split('.')[0]}", "diario", 1.0)
        return f"hecho: {text.split('.')[0]}"
    monkeypatch.setattr(chat, "handle_one", handle_one)
    monkeypatch.setattr(ui, "plan", lambda title, steps: shown.append([s["status"] for s in steps]))
    monkeypatch.setattr(ui, "_sink", None)
    monkeypatch.setattr(ui, "interactive", lambda: True)
    monkeypatch.setattr(chat.agent, "choose_profile", lambda r: chat.agent.Choice(chat.PROFILES["diario"], 8.0))
    monkeypatch.setattr(ui, "_kept", None)
    real_answer = ui.answer
    monkeypatch.setattr(ui, "answer", lambda text, *a, **k: answered.append(text) if ui._kept is None
                        else real_answer(text, *a, **k))
    out = chat.plan_flow("rutina de gimnasio", None, chat.agent.Session())
    assert shown[0] == ["pending"] * 3 and shown[1] == ["running", "pending", "pending"]
    assert shown[-1] == ["done"] * 3
    assert answered == ["hecho: tabla final"] and out == "hecho: tabla final"  # one answer in the chat: the last
    assert "Paso 3 de 3 del plan «rutina de gimnasio»" in asked[2][0] and len(asked[2][1]) == 2  # earlier steps
    assert plan.steps[0].result == "hecho: reparto de días"


def test_a_step_for_claude_still_asks_and_the_owners_step_asks_the_owner(monkeypatch):
    """2026-12-07: «se ha saltado ese primer paso» (Preguntar al dueño por sus datos): the owner's step was only
    marked and Kibo went on assuming. Now Kibo asks it in the chat and the next steps see the answer."""
    plan = _plan(_step("decidir el hosting", plans.OWNER), _step("resumir mis notas"),
                 _step("escribir el script", "claude", code=True))
    chat = _terminal(monkeypatch, ["Hetzner, 5 euros al mes", "n"])  # the owner's step, then Claude's
    monkeypatch.setattr(ui, "interactive", lambda: True)
    sent, seen = [], []
    monkeypatch.setattr(chat, "handle_one", lambda t, s, *a, **k: seen.append(list(s.turns)) or "resumen hecho")
    monkeypatch.setattr(chat, "_external_answer", lambda *a: sent.append(a) or "x")
    chat.run_plan(plan, chat.agent.Session())
    assert [s.status for s in plan.steps] == ["done", "done", "rejected"] and not sent
    assert plan.steps[0].result == "Hetzner, 5 euros al mes"
    assert seen[0][-1][1] == "Hetzner, 5 euros al mes"  # the local step sees the owner's answer


def test_an_unanswered_owners_step_is_left_to_the_owner(monkeypatch):
    plan = _plan(_step("probar en su máquina", plans.OWNER), _step("resumir"))
    chat = _terminal(monkeypatch, [""])
    monkeypatch.setattr(ui, "interactive", lambda: True)
    monkeypatch.setattr(chat, "handle_one", lambda *a, **k: "ok")
    chat.run_plan(plan, chat.agent.Session())
    assert [s.status for s in plan.steps] == ["owner", "done"]


def test_a_failed_step_stops_the_plan(monkeypatch):
    plan = _plan(_step("uno"), _step("dos"))
    chat = _terminal(monkeypatch, [])
    monkeypatch.setattr(chat, "handle_one", lambda t, *a, **k: None)
    chat.run_plan(plan, chat.agent.Session())
    assert [s.status for s in plan.steps] == ["failed", "pending"]


def test_parar_between_steps(monkeypatch):
    plan = _plan(_step("uno"), _step("dos"))
    chat = _terminal(monkeypatch, [])
    calls = iter([None, KeyboardInterrupt()])

    def cancel():
        e = next(calls)
        if e:
            raise e
    monkeypatch.setattr(ui, "check_cancel", cancel)
    monkeypatch.setattr(chat, "handle_one", lambda t, *a, **k: "ok")
    with pytest.raises(KeyboardInterrupt):
        chat.run_plan(plan, chat.agent.Session())
    assert [s.status for s in plan.steps] == ["done", "pending"]


def test_without_a_named_ai_text_steps_stay_with_kibo():
    plan = plans.normalize(_plan(_step("ejercicios", "claude"), _step("script", "claude", code=True),
                                 _step("probarla", "tú")), external=False)
    assert [s.owner for s in plan.steps] == ["local", "claude", plans.OWNER]


def test_only_the_last_step_makes_a_document_and_only_if_asked(monkeypatch):
    from kibo import core
    plan = _plan(_step("estructurar"), _step("redactar la rutina"), goal="rutina de gimnasio")
    chat = _terminal(monkeypatch, [])
    seen = []
    monkeypatch.setattr(chat, "handle_one", lambda t, *a, docs=True, **k: seen.append(docs) or "ok")
    chat.run_plan(plan, chat.agent.Session())
    assert seen == [False, False]
    monkeypatch.setattr(core, "wants_write", lambda goal, folder=None: "word" in goal)
    plan = _plan(_step("estructurar"), _step("redactar"), goal="rutina de gimnasio en un word")
    seen.clear()
    chat.run_plan(plan, chat.agent.Session())
    assert seen == [False, True]


def test_steps_that_ask_the_owner_are_dropped_and_deps_renumbered():
    """2026-12-10: Kibo cannot ask the owner during a plan; the local planner kept adding such steps."""
    p = plans.normalize(_plan(_step("Recopilar los datos del dueño"), _step("Diseñar la rutina", deps=[1]),
                              _step("Entregar la rutina completa", deps=[2]), goal="una rutina de gimnasio"),
                        external=False)
    assert [s.title for s in p.steps] == ["Diseñar la rutina", "Entregar la rutina completa"]
    assert [s.depends_on for s in p.steps] == [[], [1]]


def test_last_step_is_never_dropped():
    p = plans.normalize(_plan(_step("Diseñar la rutina"), _step("Pedir al dueño que elija la rutina", deps=[1]),
                              goal="una rutina"), external=False)
    assert len(p.steps) == 2
