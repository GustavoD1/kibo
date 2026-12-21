import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from kibo import server, skills
from kibo.app import api, library
from kibo.app.runner import Busy
from kibo.config import VAULT

T = "tok"
H = {"Authorization": f"Bearer {T}"}


class FakeRunner:
    def __init__(self):
        self.forgot = []

    def submit(self, chat_id, text, files):
        raise Busy()

    def forget(self, chat_id):
        self.forgot.append(chat_id)

    def stop(self):
        pass

    def join(self, timeout):
        pass

    def running(self):
        return self.turn

    turn = None


@pytest.fixture
def fake():
    return FakeRunner()


@pytest.fixture
def client(fake):
    return TestClient(api.create_app(T, fake))


def test_auth(client):
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer x"}).status_code == 401
    assert client.get("/").status_code == 200  # the static page needs no token
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect("/api/events") as ws:
        ws.receive_json()
    assert e.value.code == 4401


def test_status(client):
    r = client.get("/api/status", headers=H)
    assert r.status_code == 200 and r.json()["version"]


def test_status_reports_running_turn(client, fake):
    assert client.get("/api/status", headers=H).json()["running"] is None
    fake.turn = {"id": "t1", "chat": "c1"}
    assert client.get("/api/status", headers=H).json()["running"] == {"id": "t1", "chat": "c1"}


def test_models(client):
    m = client.get("/api/models", headers=H).json()
    assert m[0] == {"key": "auto", "label": "Auto", "folder_only": False}
    assert {x["key"] for x in m} == set(api.ui.MODELS)


def test_bad_folder(client):
    r = client.post("/api/chats", headers=H, json={"mode": "core", "folder": str(Path.home())})
    assert r.status_code == 400 and "carpeta personal" in r.json()["detail"]


def test_busy_and_delete(client, fake):
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    r = client.post(f"/api/chats/{c['id']}/messages", headers=H, json={"text": "hola"})
    assert r.status_code == 409 and r.json()["detail"] == "Kibo está ocupado con otra respuesta"
    assert client.delete(f"/api/chats/{c['id']}", headers=H).status_code == 204
    assert fake.forgot == [c["id"]]
    assert client.get(f"/api/chats/{c['id']}", headers=H).status_code == 404


def test_rename_and_archive(client):
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    r = client.patch(f"/api/chats/{c['id']}", headers=H, json={"title": "Piso"})
    assert r.status_code == 200 and r.json()["title"] == "Piso"
    assert client.patch(f"/api/chats/{c['id']}", headers=H, json={"archived": True}).json()["archived"] is True
    assert c["id"] not in [x["id"] for x in client.get("/api/chats?mode=chat", headers=H).json()]
    assert c["id"] in [x["id"] for x in client.get("/api/chats?mode=chat&archived=1", headers=H).json()]
    assert client.patch(f"/api/chats/{c['id']}", headers=H, json={"title": " "}).status_code == 400
    assert client.patch("/api/chats/000000000000", headers=H, json={"title": "x"}).status_code == 404
    assert client.patch(f"/api/chats/{c['id']}", json={"title": "x"}).status_code == 401


def test_decide_outside(client):
    r = client.post("/api/proposals/decide", headers=H, json={"file": "../AGENTS.md", "decision": "approve"})
    assert r.status_code == 400


def test_decide_inside():
    p = VAULT / "propuestas" / "t-prop.md"
    p.write_text("---\ntype: proposal\nkind: system\nstatus: pending\ncreated: 2026-12-01\napproved:\n---\n# Prueba\n")
    try:
        assert any(x["file"] == "propuestas/t-prop.md" for x in library.list_proposals())
        library.decide("propuestas/t-prop.md", "approve", "vale")
        text = p.read_text()
        assert "status: approved" in text and "approved: 20" in text and "vale (desde la app)" in text
    finally:
        p.unlink()


def test_add_switch_and_delete_a_skill(client):
    """2026-12-06: a skill is name + description + instructions; the app switches it off and deletes it."""
    d = {"name": "preparar-examen", "description": "Cuando pida preparar un examen, le hago un resumen y preguntas.",
         "instructions": "1. Busca sus notas del tema.\n2. Resume.\n3. Hazle 5 preguntas.", "web": False, "write": False}
    path = VAULT / "sistema" / "skills" / "preparar-examen.md"
    index = VAULT / "sistema" / "skills" / "_index.md"
    def mine():
        return next(s for s in client.get("/api/skills", headers=H).json()["mine"] if s["name"] == "preparar-examen")
    try:
        r = client.post("/api/skills", headers=H, json=d)
        assert r.status_code == 200, r.text
        e = mine()
        assert e["summary"] == d["description"] and "Hazle 5 preguntas" in e["instructions"] and e["active"]
        assert client.post("/api/skills", headers=H, json=d).status_code == 400
        assert client.patch("/api/skills/preparar-examen", headers=H, json={"active": False}).status_code == 200
        assert mine()["active"] is False and "status: off" in path.read_text()
        assert client.delete("/api/skills/preparar-examen", headers=H).status_code == 200
        assert not path.exists() and "`preparar-examen.md`" not in index.read_text()
        assert client.delete("/api/skills/query-vault", headers=H).status_code == 400   # Kibo's own: never
    finally:
        path.unlink(missing_ok=True)


def test_commands(client):
    names = {c["name"]: c for c in client.get("/api/commands?folder=0", headers=H).json()}
    assert "/plan" in names and names["/query-vault"]["kind"] == "skill"


def test_events_fanout():
    app = api.create_app(T)  # real Runner, only its emit is used
    with TestClient(app) as c, c.websocket_connect(f"/api/events?t={T}") as ws:
        app.state.emit({"type": "info", "turn": "t1"})
        assert ws.receive_json() == {"type": "info", "turn": "t1", "seq": 1}


def test_upload_too_big(client, monkeypatch):
    monkeypatch.setattr(api, "MAX_UPLOAD", 10)
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    assert client.put(f"/api/chats/{c['id']}/files/a.txt", headers=H, content=b"x" * 11).status_code == 413
    assert client.put(f"/api/chats/{c['id']}/files/a.txt", headers=H, content=b"x" * 5).json() == {"name": "a.txt"}


def test_get_chat_file(client):
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    client.put(f"/api/chats/{c['id']}/files/a.txt", headers=H, content=b"hola")
    assert client.get(f"/api/chats/{c['id']}/files/a.txt", headers=H).content == b"hola"
    assert client.get(f"/api/chats/{c['id']}/files/nada.txt", headers=H).status_code == 404
    assert client.get(f"/api/chats/{c['id']}/files/..%2Fa.txt", headers=H).status_code == 404
    with pytest.raises(KeyError):  # the HTTP client normalizes a bare ".." away
        api.chats.file_path(c["id"], "..")
    assert client.get(f"/api/chats/{c['id']}/files/a.txt").status_code == 401


def test_core_needs_folder(client):
    r = client.post("/api/chats", headers=H, json={"mode": "core"})
    assert r.status_code == 400 and "Elige una carpeta" in r.json()["detail"]


def test_decide_twice_is_refused():
    p = VAULT / "propuestas" / "t-prop2.md"
    p.write_text("---\ntype: proposal\nkind: system\nstatus: pending\ncreated: 2026-12-01\napproved:\n---\n# Prueba\n")
    try:
        library.decide("propuestas/t-prop2.md", "approve", "vale")
        with pytest.raises(ValueError, match="ya está decidida"):
            library.decide("propuestas/t-prop2.md", "reject", "no")
        assert p.read_text().count("## Decision") == 1 and "status: approved" in p.read_text()
    finally:
        p.unlink()


def test_docs_are_off(client):
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path).status_code == 404


def test_feedback_reports_outcome(client, monkeypatch):
    from kibo import __main__ as main
    from kibo.app import chats
    chat = chats.new("chat")
    chats.save(chat)
    url = f"/api/chats/{chat.id}/feedback"
    r = client.post(url, headers=H, json={"sentiment": "mal", "text": " "})
    assert r.status_code == 400 and r.json()["detail"] == "Dime qué cambiar"
    assert client.post(url, headers=H, json={"sentiment": "bien"}).status_code == 400
    monkeypatch.setattr(main, "VAULT", Path("/nonexistent"))  # no action log today: nothing to attach it to
    r = client.post(url, headers=H, json={"sentiment": "mal", "text": "más corto"})
    assert r.json() == {"ok": False, "message": "No hay ninguna respuesta de hoy a la que asociar el comentario."}
    chat.private = True  # project notes: its corrections would reach the nightly analyst
    chats.save(chat)
    assert "no guardo comentarios" in client.post(url, headers=H, json={"sentiment": "mal", "text": "más corto"}).json()["message"]


@pytest.mark.parametrize("busy", [True, False])
def test_shutdown_stops_the_model_server_only_when_idle(fake, monkeypatch, tmp_path, busy):
    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    calls = []
    monkeypatch.setattr(server, "stop", lambda only_mine=False: calls.append(only_mine))
    held = open(tmp_path / "model.lock", "w")
    if busy:  # another Kibo (the terminal) is answering with the model
        import fcntl
        fcntl.flock(held, fcntl.LOCK_EX)
    try:
        with TestClient(api.create_app(T, fake)):
            pass
    finally:
        held.close()
    assert calls == ([] if busy else [True])


def _core_chat(client, root):
    from kibo.app import chats
    c = chats.new("core", str(root))
    chats.save(c)
    return c


def test_tree_lists_core_folder(client, django):
    c = _core_chat(client, django.folder.ws.root)
    r = client.get(f"/api/chats/{c.id}/tree", headers=H).json()
    assert r["root"] == str(django.folder.ws.root) and any(f.endswith(".docx") for f in r["files"])
    assert not any(f.endswith(".env") for f in r["files"])


def test_tree_refuses_chat_mode(client):
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    assert client.get(f"/api/chats/{c['id']}/tree", headers=H).status_code == 400


def test_feedback_uses_that_chat_message(client, monkeypatch):
    from kibo import __main__ as main
    from kibo.app import chats
    from vaultlib import today_str
    log = main.VAULT / "raw" / "actions" / f"{today_str()}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"ts": "T1", "kind": "action", "request": "primera pregunta"},
            {"ts": "T2", "kind": "action", "request": "segunda pregunta"}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    c = chats.new("chat")
    c.messages = [{"role": "user", "text": "primera pregunta", "files": [], "meta": {}},
                  {"role": "kibo", "text": "r1", "files": [], "meta": {}},
                  {"role": "user", "text": "segunda pregunta", "files": [], "meta": {}},
                  {"role": "kibo", "text": "r2", "files": [], "meta": {}}]
    chats.save(c)
    seen = []
    monkeypatch.setattr(main.subprocess, "run", lambda args, **k: seen.append(args))
    try:
        r = client.post(f"/api/chats/{c.id}/feedback", headers=H, json={"sentiment": "mal", "text": "x", "index": 1})
        assert r.json()["ok"] and seen[0][seen[0].index("--ref") + 1] == "T1"
        assert client.post(f"/api/chats/{c.id}/feedback", headers=H,
                           json={"sentiment": "mal", "text": "x", "index": 0}).status_code == 400
        assert client.post(f"/api/chats/{c.id}/feedback", headers=H,
                           json={"sentiment": "mal", "text": "x", "index": 9}).status_code == 400
    finally:
        log.unlink()


def test_ws_replays_since():
    app = api.create_app(T)
    with TestClient(app) as c:
        for n in range(3):
            app.state.emit({"type": "info", "n": n})
        with c.websocket_connect(f"/api/events?t={T}&since=1") as ws:
            assert [ws.receive_json()["seq"] for _ in range(2)] == [2, 3]


def test_tree_of_removed_folder_is_400(client, tmp_path):
    import shutil
    root = tmp_path / "gone"
    root.mkdir()
    c = _core_chat(client, root)
    shutil.rmtree(root)
    assert client.get(f"/api/chats/{c.id}/tree", headers=H).status_code == 400
    assert client.get("/api/status", headers=H).status_code == 200


def test_ws_bad_since_still_live():
    app = api.create_app(T)
    with TestClient(app) as c, c.websocket_connect(f"/api/events?t={T}&since=abc") as ws:
        app.state.emit({"type": "info"})
        assert ws.receive_json()["seq"] == 1


def test_status_loaded_label(client, monkeypatch):
    p = next(iter(api.config.PROFILES.values()))
    monkeypatch.setattr(api.model_server, "current", lambda: {"model": p.model})
    assert client.get("/api/status", headers=H).json()["loaded"]["label"] == (p.label or p.model.split("/")[-1])
    monkeypatch.setattr(api.model_server, "current", lambda: {"model": "org/Some-Model-4bit"})
    assert client.get("/api/status", headers=H).json()["loaded"]["label"] == "Some-Model-4bit"
    monkeypatch.setattr(api.model_server, "current", lambda: None)
    assert client.get("/api/status", headers=H).json()["loaded"] is None
    for bad in ({"pid": 1}, {"pid": 1, "model": None}, {"pid": 1, "model": 3}, {"pid": 1, "model": ""}):
        monkeypatch.setattr(api.model_server, "current", lambda bad=bad: bad)
        r = client.get("/api/status", headers=H)
        assert r.status_code == 200 and r.json()["loaded"] == bad


def test_edit_a_skill_keeps_status_and_date_and_can_rename_it(client):
    """2026-12-06: «Editar» rewrites the skill in place (no delete + create); only the owner's own skills."""
    d = {"name": "zz-editar", "description": "Cuando pida x.", "instructions": "Haz x.", "web": False, "write": False}
    path = VAULT / "sistema" / "skills" / "zz-editar.md"
    renamed = VAULT / "sistema" / "skills" / "zz-renombrada.md"
    index = VAULT / "sistema" / "skills" / "_index.md"
    try:
        assert client.post("/api/skills", headers=H, json=d).status_code == 200
        client.patch("/api/skills/zz-editar", headers=H, json={"active": False})
        path.write_text(path.read_text().replace(f"created: {skills.today_str()}", "created: 2026-01-02"))
        r = client.put("/api/skills/zz-editar", headers=H,
                       json={**d, "description": "Cuando pida y.", "instructions": "Haz y.", "web": True})
        assert r.status_code == 200, r.text
        text = path.read_text()
        assert "Haz y." in text and "Haz x." not in text and "status: off" in text and "created: 2026-01-02" in text
        assert "web_search" in text
        assert "| Cuando pida y. |" in index.read_text() and "Cuando pida x." not in index.read_text()
        assert client.put("/api/skills/zz-editar", headers=H, json={**d, "instructions": ""}).status_code == 400
        assert client.put("/api/skills/zz-editar", headers=H, json={**d, "name": "query-vault"}).status_code == 400
        assert client.put("/api/skills/query-vault", headers=H, json=d).status_code == 400
        # 2026-12-06: the owner wants to rename a skill from Editar
        r = client.put("/api/skills/zz-editar", headers=H, json={**d, "name": "Zz Renombrada", "description": "Cuando pida y."})
        assert r.json() == {"file": "sistema/skills/zz-renombrada.md"}
        assert not path.exists() and "status: off" in renamed.read_text() and "created: 2026-01-02" in renamed.read_text()
        assert "`zz-renombrada.md`" in index.read_text() and "`zz-editar.md`" not in index.read_text()
    finally:
        path.unlink(missing_ok=True)
        renamed.unlink(missing_ok=True)


def test_import_a_skill_file_is_only_a_draft(client):
    """2026-12-06: «Importar» reads any SKILL.md (full YAML, Claude's allowed-tools) and saves nothing."""
    text = ("---\nname: PDF Tools\ndescription: >\n  Saca el texto de un PDF.\n  Úsala con PDFs.\n"
            "allowed-tools: Read, WebFetch\n---\n\n# PDF tools\n\n1. Lee el archivo.\n")
    r = client.post("/api/skills/parse", headers=H, json={"text": text, "filename": "SKILL.md"})
    assert r.json() == {"name": "pdf-tools", "description": "Saca el texto de un PDF. Úsala con PDFs.",
                        "instructions": "1. Lee el archivo.", "web": True, "write": False}
    assert not (VAULT / "sistema" / "skills" / "pdf-tools.md").exists()
    plain = client.post("/api/skills/parse", headers=H, json={"text": "Cuando pida x, haz x.\n\n1. x", "filename": "hacer-x.md"})
    assert plain.json()["name"] == "hacer-x" and plain.json()["description"] == "Cuando pida x, haz x."
    assert client.post("/api/skills/parse", headers=H, json={"text": " "}).status_code == 400


def test_new_skill_from_one_sentence_is_drafted_not_saved(client, monkeypatch):
    seen = []
    def fake(text):
        seen.append(text)
        return skills.SkillDraft(name="Resumen Diario", description="d", instructions="i")
    monkeypatch.setattr(skills, "draft_local", fake)
    r = client.post("/api/skills/draft", headers=H, json={"text": "resúmeme el día"})
    assert r.json()["name"] == "resumen-diario" and seen == ["resúmeme el día"]
    assert not (VAULT / "sistema" / "skills" / "resumen-diario.md").exists()
    monkeypatch.setattr(skills, "draft_local", lambda t: (_ for _ in ()).throw(RuntimeError("sin memoria\nmás")))
    r = client.post("/api/skills/draft", headers=H, json={"text": "x"})
    assert r.status_code == 400 and "No he podido redactarla: sin memoria" in r.text


def test_skill_usage_comes_from_the_action_log(monkeypatch):
    log = VAULT / "raw" / "actions" / "2020-01-02.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"kind": "action", "ts": "2020-01-02T10:00", "request": "a", "action": "Answered locally (diario, skill zz-uso)", "outcome": "ok"},
            {"kind": "action", "ts": "2020-01-03T10:00", "request": "b", "action": "search_web", "tools": ["skill zz-uso"], "outcome": "ok"},
            {"kind": "action", "ts": "2020-01-04T10:00", "request": "[skill] zz-uso", "action": "Edited skill zz-uso", "outcome": "ok"},
            {"kind": "action", "ts": "2020-01-05T10:00", "request": "c", "action": "Local run failed (skill zz-uso)", "outcome": "failed"}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    try:
        assert skills.usage()["zz-uso"] == {"count": 2, "last": "2020-01-03"}
    finally:
        log.unlink()


def test_proposed_skill_says_why():
    p = VAULT / "propuestas" / "zz-why-skills-candidatas.md"
    a = skills.SkillDraft(name="zz-a", description="a", instructions="a")
    b = skills.SkillDraft(name="zz-b", description="b", instructions="b")
    p.write_text("---\nstatus: pending\n---\n# C\n\n" + "".join(
        f"## {i}. {d.title}\n\n**Por qué:** {why}\n\n<!-- kibo-skill-json:{d.model_dump_json()} -->\n"
        for i, (d, why) in enumerate([(a, "pediste a 3 veces"), (b, "pediste b 4 veces")], 1)))
    try:
        got = {x["name"]: x["why"] for x in library.list_skills()["proposed"] if x["name"].startswith("zz-")}
        assert got == {"zz-a": "pediste a 3 veces", "zz-b": "pediste b 4 veces"}
    finally:
        p.unlink()


def test_tools_listed(client):
    r = client.get("/api/tools", headers=H)
    assert r.status_code == 200
    assert {"name": "search", "desc": "buscar palabras exactas en el vault"} in r.json()


def test_proposed_skill_carries_file_and_draft():
    d = {"name": "zz-candidata", "title": "Candidata", "summary": "x", "trigger": "t", "keywords": ["frase uno", "frase dos"],
         "tools": ["search"], "weight": "routine", "inputs": [], "steps": ["a", "b"], "output": "o", "never": ["n"]}
    p = VAULT / "propuestas" / "zz-test-skills-candidatas.md"
    p.write_text("---\nstatus: pending\n---\n# C\n" + "<!-- kibo-skill-json:" + json.dumps(d) + " -->\n")
    try:
        e = next(x for x in library.list_skills()["proposed"] if x["name"] == "zz-candidata")
        assert e["file"] == "propuestas/zz-test-skills-candidatas.md" and e["instructions"].startswith("1. a\n2. b")
    finally:
        p.unlink()


def _cand(name, kws):
    return {"name": name, "title": name.title(), "summary": "x", "trigger": "t", "keywords": kws, "tools": ["search"],
            "weight": "routine", "inputs": [], "steps": ["a", "b"], "output": "o", "never": ["n"]}


@pytest.fixture
def cands():
    p = VAULT / "propuestas" / "zz-c-skills-candidatas.md"
    a, b = _cand("zz-uno", ["preparar examen", "estudiar para"]), _cand("zz-dos", ["organizar viaje", "planear vacaciones"])
    p.write_text("---\ntype: proposal\nstatus: pending\napproved:\n---\n# C\n" + "".join(
        f"\n## {i}. x\n<!-- kibo-skill-json:{json.dumps(d)} -->\n" for i, d in enumerate([a, b], 1)))
    yield p
    for f in [p, VAULT / "sistema" / "skills" / "zz-uno.md", VAULT / "sistema" / "skills" / "zz-dos.md"]:
        f.unlink(missing_ok=True)


def _decide(client, name, decision, file="propuestas/zz-c-skills-candidatas.md"):
    return client.post("/api/skills/candidates/decide", headers=H, json={"file": file, "name": name, "decision": decision})


def _names(client):
    return [s["name"] for s in client.get("/api/skills", headers=H).json()["proposed"]]


def test_discard_one_candidate_keeps_sibling_and_file_pending(client, cands):
    assert _decide(client, "zz-uno", "discard").status_code == 200
    assert _names(client) == ["zz-dos"]
    text = cands.read_text()
    assert "status: pending" in text and "- zz-uno: descartada (" in text and "## Decision" in text


def test_installing_last_candidate_applies_file(client, cands):
    _decide(client, "zz-uno", "discard")
    assert _decide(client, "zz-dos", "install").status_code == 200
    text = cands.read_text()
    assert "status: applied" in text and "approved: 20" in text and "- zz-dos: instalada (" in text
    assert (VAULT / "sistema" / "skills" / "zz-dos.md").exists()


def test_discarding_all_rejects_file(client, cands):
    _decide(client, "zz-uno", "discard")
    _decide(client, "zz-dos", "discard")
    assert "status: rejected" in cands.read_text()


def test_candidate_decide_errors(client, cands):
    assert _decide(client, "nope", "discard").status_code == 400
    assert _decide(client, "zz-uno", "maybe").status_code == 400
    assert _decide(client, "zz-uno", "discard", "propuestas/../kibo.toml").status_code == 400
    assert _decide(client, "zz-uno", "discard", "../kibo.toml").status_code == 400
    _decide(client, "zz-uno", "discard")
    assert _decide(client, "zz-uno", "discard").status_code == 400


def test_proposal_has_body():
    p = VAULT / "propuestas" / "zz-body.md"
    p.write_text("---\nstatus: pending\n---\n# T\n\n<!-- research: fill Queries\nbelow -->\nTexto largo " + "x" * 5000)
    try:
        e = next(x for x in library.list_proposals() if x["file"] == "propuestas/zz-body.md")
        assert e["body"].startswith("# T") and 3900 < len(e["body"]) <= 4000
        assert "<!--" not in e["body"] and "Queries" not in e["body"]  # the template's comments are not shown
    finally:
        p.unlink()


def test_download_asks_where_and_saves_there(client, monkeypatch, tmp_path):
    """2026-12-06: «Descargar» always went to Downloads; the owner wants to choose where, like any Mac app."""
    asked, answers = [], [tmp_path / "Mis docs" / "Informe final", None]
    (tmp_path / "Mis docs").mkdir()
    monkeypatch.setattr(api, "ask_save_path", lambda name: asked.append(name) or answers.pop(0))
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: None)
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    client.put(f"/api/chats/{c['id']}/files/Informe.docx", headers=H, content=b"doc")
    r = client.post(f"/api/chats/{c['id']}/files/Informe.docx/download", headers=H).json()
    assert asked == ["Informe.docx"] and r["path"] == str(tmp_path / "Mis docs" / "Informe final.docx")
    assert Path(r["path"]).read_bytes() == b"doc"
    assert client.post(f"/api/chats/{c['id']}/files/Informe.docx/download", headers=H).json() == {"cancelled": True}


def test_save_dialog_cancel_and_failure(monkeypatch):
    import subprocess as sp
    monkeypatch.setattr(api.sys, "platform", "darwin")
    out = {"r": sp.CompletedProcess([], 1, "", "execution error: User canceled. (-128)")}
    monkeypatch.setattr(api.subprocess, "run", lambda cmd, **k: out["r"])
    assert api.ask_save_path("a.docx") is None
    out["r"] = sp.CompletedProcess([], 0, "/Users/x/a.docx\n", "")
    assert api.ask_save_path("a.docx") == Path("/Users/x/a.docx")
    out["r"] = sp.CompletedProcess([], 1, "", "no System Events")
    with pytest.raises(OSError):
        api.ask_save_path("a.docx")


def test_download_without_dialog_copies_to_downloads_without_overwriting(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "ask_save_path", lambda name: (_ for _ in ()).throw(OSError("sin diálogo")))
    monkeypatch.setattr(api, "DOWNLOADS", tmp_path)
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: None)
    c = client.post("/api/chats", headers=H, json={"mode": "chat"}).json()
    client.put(f"/api/chats/{c['id']}/files/Informe.docx", headers=H, content=b"doc")
    a = client.post(f"/api/chats/{c['id']}/files/Informe.docx/download", headers=H).json()["path"]
    b = client.post(f"/api/chats/{c['id']}/files/Informe.docx/download", headers=H).json()["path"]
    assert Path(a).name == "Informe.docx" and Path(b).name == "Informe (1).docx" and Path(b).read_bytes() == b"doc"
    assert client.post(f"/api/chats/{c['id']}/files/nada.docx/download", headers=H).status_code == 404
