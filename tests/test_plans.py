"""«planifica X»: plan with steps, owners and briefings, approved step by step in the terminal (2026-12-03)."""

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


def test_note_round_trip_and_history():
    plan = _plan(_step("uno"), _step("dos", "claude", code=True))
    plan.decisions.append("2026-12-03: plan aprobado en la terminal")
    rel = plans.save(plan)
    assert rel in plans.pending()
    plans.decide(plan, 0, "done", "ok", why="aprobado, hecho en local")
    plans.decide(plan, 1, "rejected", why="no aprobado en la terminal")
    text = (plans.VAULT / rel).read_text(encoding="utf-8")
    assert "kind: plan" in text and "status: applied" in text and "## 2. dos" in text
    assert "Responsable:** Claude" in text and "no aprobado en la terminal" in text
    back = plans.load(rel)
    assert [s.status for s in back.steps] == ["done", "rejected"] and rel not in plans.pending()


def _terminal(monkeypatch, answers):
    from kibo import __main__ as chat
    it = iter(answers)
    monkeypatch.setattr(ui, "ask", lambda *a, **k: next(it))
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    return chat


def test_each_step_needs_its_own_yes(monkeypatch):
    plan = _plan(_step("decidir el hosting", plans.OWNER), _step("resumir mis notas"),
                 _step("escribir el script", "claude", code=True))
    plans.save(plan)
    chat = _terminal(monkeypatch, ["s", "n"])
    sent = []
    monkeypatch.setattr(chat, "handle_one", lambda t, *a, **k: "resumen hecho")
    monkeypatch.setattr(chat, "_external_answer", lambda *a: sent.append(a) or "x")
    chat.run_plan(plan, chat.agent.Session())
    assert [s.status for s in plan.steps] == ["owner", "done", "rejected"] and not sent


def test_failed_step_can_be_replanned(monkeypatch):
    plan = _plan(_step("escribir el script", "claude", code=True))
    plans.save(plan)
    chat = _terminal(monkeypatch, ["s", "r", "s", "s"])   # send · fails → replan · accept new plan · do new step
    monkeypatch.setattr(chat, "_external_answer", lambda *a: None)
    monkeypatch.setattr(executors.Executor, "available", lambda self: True)
    monkeypatch.setattr(chat, "_folder_files", lambda *a: ("", ""))
    feedback = []
    monkeypatch.setattr(plans, "draft", lambda g, c, fb, prev, p, keep: (feedback.append(fb), plans.normalize(
        _plan(_step("pedírselo a ChatGPT a mano", "chatgpt"))))[1])
    monkeypatch.setattr(chat, "manual_prompt", lambda *a, **k: None)
    out = chat.run_plan(plan, chat.agent.Session())
    assert "falló" in feedback[0] and "Claude no ha respondido" in feedback[0]
    assert out and plans.load(plan.file).steps[0].status == "manual"


def test_planes_continues_that_plan_with_the_click_as_its_yes(monkeypatch):
    """2026-12-06: «Seguir» in Planes opened an empty chat. Now the button runs that plan's next step (the click is
    the yes) and the steps after it still ask."""
    plan = _plan(_step("uno"), _step("dos"), _step("tres"), goal="zz plan de planes")
    plans.save(plan)
    plans.decide(plan, 0, "done", "ok")
    chat = _terminal(monkeypatch, ["p"])  # asked only for step 3: stop there
    done = []
    monkeypatch.setattr(chat, "handle_one", lambda t, *a, **k: done.append(t) or "hecho")
    try:
        chat.continue_plan(plan.file, chat.agent.Session())
        assert done == [plans.task(plan.steps[1]) + chat.LOCAL_PART]
        assert [s.status for s in plans.load(plan.file).steps] == ["done", "done", "pending"]
        assert chat.PLAN_FILE_RE.fullmatch(plan.file) and not chat.PLAN_FILE_RE.fullmatch("migrar a Postgres")
    finally:
        (plans.VAULT / plan.file).unlink()


def test_planes_skip_done_and_discard():
    from kibo.app import library
    plan = _plan(_step("uno"), _step("llamar", plans.OWNER), _step("tres"), goal="zz plan de botones")
    plans.save(plan)
    try:
        e = next(p for p in library.list_plans() if p["file"] == plan.file)
        assert e["next"] == 0 and [s["status"] for s in e["steps"]] == ["pending"] * 3 and e["steps"][1]["mine"]
        library.plan_step(plan.file, 0, "skip")
        with pytest.raises(ValueError):
            library.plan_step(plan.file, 2, "done")  # «Ya lo he hecho» is only for the owner's own steps
        library.plan_step(plan.file, 1, "done")
        assert [s.status for s in plans.load(plan.file).steps] == ["rejected", "done", "pending"]
        library.discard_plan(plan.file)
        assert plans.load(plan.file).steps[2].status == "rejected" and plan.file not in plans.pending()
        with pytest.raises(ValueError):
            library.plan_step("../kibo.toml", 0, "skip")
    finally:
        (plans.VAULT / plan.file).unlink()
