"""The project notes, the questions about them and the private chat they create. All names are made up."""

import pytest

from kibo import __main__ as main
from kibo import agent, delegate, executors, npu, projects, server, trajectory, ui, web
from kibo.app import chats
from kibo.app.runner import Runner

NOTE = """---
status: {status}
updated: {updated}
links: [[otra]], /ruta/suelta
---
# {title}

Una frase de **resumen** con `codigo` y [[x|enlace]].

## Pendiente
- Lo pendiente

## Próximo paso
- Probar el riego automático
- Otra cosa

## Estado actual
Funciona el sensor.
"""


@pytest.fixture
def notes(tmp_path, monkeypatch):
    d = tmp_path / "notas"
    d.mkdir()

    def add(slug, title, status="active", updated="2026-01-10"):
        (d / f"{slug}.md").write_text(NOTE.format(title=title, status=status, updated=updated))
    add("huerto-listo", "Huerto Listo", updated="2026-02-01")
    add("faro", "Faro de Papel", "paused", "2026-03-01")
    add("viejo", "Cometa vieja", "done", "2026-04-01")
    add("_plantilla", "Plantilla")
    add("huerto-privado", "Secreto")
    (d / "roto.md").write_bytes(b"\xff\xfe\xfa")
    (d / "_index.md").write_text("- [[huerto-listo]] — activo (con calma) — Riego del balcón (2026-02-01)\n")
    monkeypatch.setitem(projects.SETTINGS, "projects", {"notes": str(d), "folders": {"faro": str(tmp_path)}})
    return d


def test_load(notes):
    got = projects.load()
    assert [p.slug for p in got] == ["huerto-listo", "faro", "viejo"]
    p = got[0]
    assert (p.title, p.status, p.updated, p.private) == ("Huerto Listo", "active", "2026-02-01", True)
    assert p.summary == "Riego del balcón" and p.next == "Probar el riego automático"
    assert got[1].summary == "Una frase de resumen con codigo y enlace." and got[1].folder == notes.parent


@pytest.mark.parametrize("text,slug", [
    ("Kibo, ¿por dónde íbamos con el huerto?", "huerto-listo"),
    ("oye Kibo, retoma Faro", "faro"),
    ("¿cómo va el huerto listo?", "huerto-listo"),
    ("¿qué falta en la cometa?", "viejo"),
    ("próximo paso de Faro", "faro"),
    ("¿por dónde íbamos con el submarino?", None),
    ("¿cómo va el proyecto?", None),
    ("escribe un poema sobre mis proyectos", None),
])
def test_parse(notes, text, slug):
    got = projects.parse(text)
    assert (got.slug if got else None) == slug


@pytest.mark.parametrize("text", ["¿en qué proyectos ando?", "qué proyectos tengo", "mis proyectos",
                                  "Kibo, lista de proyectos"])
def test_parse_list(notes, text):
    assert projects.parse(text) == "list"


@pytest.fixture
def local(monkeypatch, rec_sink):
    """A local model that records what it is asked; any way out of the Mac fails the test."""
    asked = []

    def run(request, route, choice, session):
        asked.append(request)
        return agent.RunResult("Quedó en el sensor; sigue probar el riego.", [], [], [], "diario", "m", 0.1)
    monkeypatch.setattr(agent, "run", run)
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    monkeypatch.setattr(server, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(npu, "available", lambda: False)
    monkeypatch.setattr(executors, "run", lambda *a, **k: pytest.fail("sent out"))
    monkeypatch.setattr(web, "context", lambda *a, **k: pytest.fail("searched the web"))
    return asked, rec_sink


def said(sink, kind):
    return " ".join(str(c[1][0]) for c in sink.calls if c[0] == kind)


def test_the_note_goes_in_and_the_chat_turns_private(notes, local):
    asked, sink = local
    s = agent.Session()
    main.handle("Kibo, ¿por dónde íbamos con el huerto?", s, "claude")
    assert s.private and not delegate.private_chat
    assert asked[0].index("## Estado actual") < asked[0].index("## Próximo paso") < asked[0].index("Una frase")

    for text, forced in [("pídele a Claude que lo revise", None), ("y ahora qué más", "claude"),
                         ("búscalo en internet", None), ("pregúntale a ChatGPT por esto", None)]:
        sink.calls.clear()
        main.handle(text, s, forced)
        assert "notas de tus proyectos" in said(sink, "warn") + said(sink, "info"), text
        assert "Ajustes" not in said(sink, "warn") + said(sink, "info")
    assert len(asked) == 5
    assert main.save_chat_flow("guarda este chat", s) is None


def test_every_way_out_is_locked(notes):
    brief = delegate.Brief("GOAL: x", [], 1)
    with delegate.private(True):
        assert not delegate.web_enabled()
        for way in (lambda: delegate.build_briefing("x"), lambda: delegate.call("x"),
                    lambda: delegate.write_manual(brief)):
            with pytest.raises(delegate.GuardError, match="no salen de este Mac"):
                way()


def test_plan_with_claude_stays_local(notes, local, monkeypatch):
    from kibo.config import PROFILES
    monkeypatch.setitem(PROFILES, "foco", PROFILES["diario"])
    _, sink = local
    seen = []

    def draft(goal, ctx, fb, prev, planner):
        seen.append(planner)
        raise RuntimeError("basta")
    monkeypatch.setattr(main.plans, "draft", draft)
    main.run_line("planifica con Claude el riego", agent.Session(private=True), None)
    assert seen == [None] and "Lo planifico yo" in said(sink, "warn")


def test_the_action_log_says_nothing_of_a_private_chat(monkeypatch):
    seen = []
    monkeypatch.setattr(agent.subprocess, "run", lambda args, **k: seen.append(" ".join(args)))
    with delegate.private(True):
        agent.log("¿qué falta en el faro?", "Plan run in the chat: Pintar el faro", ["plan"])
        assert main.record_feedback("el faro no", "negative")[0] is False
    agent.log("hola", "Answered", [])
    assert len(seen) == 2 and "faro" not in seen[0] and agent.PRIVATE_LOG in seen[0] and "hola" in seen[1]


def test_a_tie_goes_to_the_project_called_that(notes):
    (notes / "web-faro.md").write_text(NOTE.format(title="La página del Faro", status="active", updated="2026-05-01"))
    assert projects.parse("¿cómo va faro?").slug == "faro"  # not the newest one that mentions it


def test_the_exact_name_wins_over_a_newer_one(notes):
    (notes / "faro-web.md").write_text(NOTE.format(title="Faro web", status="active", updated="2026-05-01"))
    (notes / "app-c3.md").write_text(NOTE.format(title="App C3", status="draft", updated="2026-01-01"))
    (notes / "faro.md").write_text(NOTE.format(title="Faro", status="active", updated="2026-01-01"))
    assert projects.parse("¿Por dónde íbamos con Faro?").slug == "faro"
    assert projects.parse("¿Por dónde íbamos con App C3?").slug == "app-c3"


def test_a_private_chat_writes_nothing_in_the_notes(notes, local, monkeypatch):
    asked, sink = local
    assert main.handle("apunta que el siguiente paso es pintar el faro", agent.Session(private=True), None) is None
    assert not asked and "No lo escribo en tus notas" in said(sink, "warn")
    main.handle("apunta que el siguiente paso es pintar la valla", agent.Session(), None)
    assert len(asked) == 1  # a normal chat still does


def test_mal_right_after_a_private_turn(tmp_path, monkeypatch):
    from vaultlib import today_str
    monkeypatch.setattr(main, "VAULT", tmp_path)
    monkeypatch.setattr(main.subprocess, "run", lambda *a, **k: pytest.fail("recorded"))
    (tmp_path / "raw/actions").mkdir(parents=True)
    (tmp_path / "raw/actions" / f"{today_str()}.jsonl").write_text(
        '{"ts": "1", "request": "otra cosa"}\n{"ts": "2", "request": "%s"}\n' % agent.PRIVATE_LOG)
    ok, msg = main.record_feedback("no, era llamar a Marta", "negative")
    assert not ok and "no salen de este Mac" in msg


def test_dictation_in_a_private_chat_is_not_saved(notes, monkeypatch, rec_sink):
    from kibo import voice
    monkeypatch.setattr(voice, "stop_speaking", lambda: None)
    monkeypatch.setattr(voice, "flush_input", lambda: None)
    monkeypatch.setattr(voice, "capture", lambda **k: "el faro lleva dos capas")
    monkeypatch.setattr(voice, "save_dictation", lambda *a: pytest.fail("saved"))
    got = []
    monkeypatch.setattr(main, "handle", lambda text, *a: got.append(text))
    main.voice_turn(agent.Session(private=True), None)
    assert got == ["el faro lleva dos capas"]


def test_no_trajectory(monkeypatch):
    from kibo.config import PROFILES
    from kibo.router import route

    class Result:
        output = "hola"
        all_messages = new_messages = staticmethod(lambda: [])

    class Bot:
        run_sync = staticmethod(lambda *a, **k: Result())
    monkeypatch.setattr(server, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(agent, "_agent", lambda *a, **k: Bot())
    monkeypatch.setattr(trajectory, "record", lambda **k: pytest.fail("recorded"))
    agent.run("hola", route("hola"), agent.Choice(PROFILES["diario"], 8.0), agent.Session(private=True))


def test_private_survives_a_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(chats, "ROOT", tmp_path)
    chat = chats.new("chat")
    chats.save(chat)
    runner = Runner(lambda ev: None)
    session, folder = runner._session(chat)
    session.private = True
    runner._save(chat, 0)
    assert Runner(lambda ev: None)._session(chats.load(chat.id))[0].private

    runner = Runner(lambda ev: None)  # /nuevo makes a new session, but the messages are still in the chat
    fresh = chats.load(chat.id)
    folder = runner._session(fresh)[1]
    runner._sessions[chat.id] = (agent.Session(), folder)
    runner._events = []
    runner._save(fresh, len(fresh.messages))
    assert chats.load(chat.id).private and runner._sessions[chat.id][0].private
    ui.set_sink(None)


def test_list_without_a_model(notes, local):
    asked, sink = local
    s = agent.Session()
    out = main.handle("mis proyectos", s, None)
    assert out.splitlines() == ["- **Huerto Listo** (2026-02-01): Probar el riego automático",
                                "- **Faro de Papel** (2026-03-01): Probar el riego automático"]
    assert not asked and s.private


def test_preferences_only_communication(tmp_path, monkeypatch):
    from kibo import prompt
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki" / "preferences.md").write_text("# P\n\n## Communication\n- Corto.\n\n## Never\n- Jamás.\n")
    monkeypatch.setattr(prompt, "VAULT", tmp_path)
    got = prompt.build("query-vault", "2026-01-01", True)
    assert "- Corto." in got and "Jamás" not in got and got.index("Hoy:") < got.index("Corto") < got.index("Skill ")
    assert "Corto" not in prompt.build("query-vault", "2026-01-01")


def test_api_team_and_projects(notes, monkeypatch):
    from fastapi.testclient import TestClient

    from kibo.app import api
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(api.memory, "available_gb", lambda: 3.0)
    client = TestClient(api.create_app("t", object()))
    head = {"Authorization": "Bearer t"}
    team = client.get("/api/team", headers=head).json()
    assert team["free_gb"] == 3.0 and team["models"][0]["missing_gb"] == 4.0 and not team["models"][0]["fits"]
    assert team["worker"]["available"] is False and team["worker"]["model"] is None
    assert {e["key"] for e in team["external"]} == {"claude", "chatgpt"}
    got = client.get("/api/projects", headers=head).json()
    assert got[1]["folder"] == str(notes.parent) and got[0]["folder"] is None and "Funciona" not in str(got)
