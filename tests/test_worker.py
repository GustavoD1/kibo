"""OpenCode on a locked copy: what it is asked, what it may touch and what comes back. OpenCode never runs here."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from kibo import __main__ as main
from kibo import agent, core, edits, memory, server, ui, worker
from kibo.config import PROFILES, Profile


@pytest.mark.parametrize("text,task", [
    ("pídele a OpenCode que arregle el test", "Arregle el test"),
    ("que lo haga opencode: arregla el test", "Arregla el test"),
    ("opencode, arregla el test", "Arregla el test"),
    ("usa open code para arreglar el test", "Arreglar el test"),
    ("¿qué es OpenCode?", None),
    ("abre OpenCode", None),
    ("¿qué puedo hacer con OpenCode?", None),
    ("arregla el test con opencode", "arregla el test con opencode"),
    ("Kibo, quiero que corrijas la suma usando OpenCode", "Kibo, quiero que corrijas la suma usando OpenCode"),
    ("arregla el problema de login con OpenCode", "arregla el problema de login con OpenCode"),
    ("¿me puedes arreglar el test con OpenCode?", "¿me puedes arreglar el test con OpenCode?"),
    ("compara Cursor con OpenCode", None),
    ("haz una tabla de diferencias de Cursor con OpenCode", None),
    ("he tenido un problema con opencode, ayúdame", None),
    ("ayer estuve trabajando con OpenCode", None),
])
def test_parse(text, task):
    assert worker.parse(text) == task


@pytest.fixture
def job(tmp_path, monkeypatch, rec_sink):
    """A folder in a git repo, a code model that «fits», and a runner that edits the copy like OpenCode would."""
    root = (tmp_path / "proyecto").resolve()
    root.mkdir()
    (root / "mates.py").write_text("def suma(a, b):\n    return a - b\n")
    (root / "viejo.py").write_text("x = 1\n")
    (root / ".env").write_text("CLAVE=123\n")
    (root / ".gitignore").write_text("*.log\n")
    (tmp_path / "secreto.txt").write_text("nada")
    (root / "enlace.txt").symlink_to(tmp_path / "secreto.txt")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    monkeypatch.setitem(PROFILES, "code", Profile("code", "m.gguf", 5.0, 32768, "", label="Arbusto"))
    monkeypatch.setattr(worker, "available", lambda: (True, ""))
    monkeypatch.setattr(memory, "available_gb", lambda: 20.0)
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(server, "ensure", lambda p: None)
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    session = agent.Session(folder=core.Folder(core.Workspace(root), "resumen"))
    seen = {}

    def runner(w, message, profile, minutes, on_event, extra=lambda obra: None):
        obra = w / "obra"
        seen.update(w=w, files=sorted(p.name for p in obra.iterdir()), message=message)
        (obra / "mates.py").write_text("def suma(a, b):\n    return a + b\n")
        (obra / "nuevo.py").write_text("y = 2\n")
        (obra / "viejo.py").unlink()
        (obra / "salida.log").write_text("ruido")
        extra(obra)
        on_event({"type": "tool_use", "part": {"tool": "shell", "state": {  # as OpenCode 2.5 sends it
            "status": "completed", "input": {"command": "python -m pytest"},
            "metadata": {"metadata": {"status": "completed", "exit": 0}}}}})
        on_event({"type": "tool_use", "part": {"tool": "bash", "state": {  # and before
            "status": "completed", "input": {"command": "python roto.py"}, "metadata": {"exit": 1}}}})
        on_event({"type": "text", "part": {"text": "He cambiado la suma."}})
        on_event({"type": "step_finish", "part": {"tokens": {"input": 4000, "output": 200}}})
        on_event({"type": "tool_use"})
        return ""

    return root, session, runner, seen, rec_sink


def files(root):
    return {p.name: p.read_text() for p in root.iterdir() if p.is_file() and not p.is_symlink()}


def test_yes_applies_and_undo_returns_everything(job):
    root, session, runner, seen, sink = job
    before = files(root)
    at_question = []
    ask = lambda *a, **k: at_question.append(files(root)) or "t"  # noqa: E731
    sink.ask = ask
    out = worker.flow("arregla la suma", session, runner=runner)
    assert at_question[0] == before  # untouched until the yes
    assert seen["files"] == [".gitignore", "mates.py", "viejo.py"]  # no .env, no link, no .git
    assert "`python -m pytest` → bien\n- `python roto.py` → falló" in out and not seen["w"].exists()
    after = files(root)
    assert "a + b" in after["mates.py"] and "nuevo.py" in after and "viejo.py" not in after
    assert "salida.log" not in after and after[".env"] == "CLAVE=123\n"  # ignored out; secret not deleted
    assert edits.undo(session.folder.ws)
    assert files(root) == before


def test_a_package_called_like_the_folder_is_not_the_root(job):
    root, session, runner, _, sink = job

    def package(*a):
        def extra(obra):
            (obra / root.name).mkdir()
            (obra / root.name / "mates.py").write_text("otro archivo\n")
        return runner(*a, extra=extra)
    sink.reply = "t"
    worker.flow("arregla la suma", session, runner=package)
    assert "a + b" in (root / "mates.py").read_text()
    assert (root / root.name / "mates.py").read_text() == "otro archivo\n"
    assert "salida.log" in str([c for c in sink.calls if c[0] == "warn"])  # ignored by git: left out, and said


def test_no_changes_nothing(job):
    root, session, runner, _, sink = job
    before = files(root)
    sink.reply = "n"
    worker.flow("arregla la suma", session, runner=runner)
    assert files(root) == before


def test_original_changed_meanwhile_is_not_overwritten(job):
    root, session, runner, _, sink = job

    def meanwhile(*a):
        return runner(*a, extra=lambda obra: (root / "mates.py").write_text("lo mío\n"))
    sink.reply = "t"
    worker.flow("arregla la suma", session, runner=meanwhile)
    assert (root / "mates.py").read_text() == "lo mío\n" and (root / "nuevo.py").exists()
    assert any(c[0] == "warn" and "mientras OpenCode" in c[1][0] for c in sink.calls)


def test_timeout_proposes_nothing(job):
    root, session, runner, _, sink = job
    before = files(root)

    def slow(*a):
        runner(*a)
        raise TimeoutError("se ha agotado el tiempo")
    assert worker.flow("arregla", session, runner=slow) is None
    assert files(root) == before and not any(c[0] == "ask" for c in sink.calls)


def test_a_bad_ending_is_said(job):
    root, session, runner, _, sink = job
    sink.ask = lambda *a, **k: "n"
    worker.flow("arregla la suma", session, runner=lambda *a: runner(*a) or "OpenCode ha terminado con error 1")
    assert "no ha terminado bien" in str(vars(sink))


def test_no_ram(job, monkeypatch):
    _, session, runner, seen, sink = job
    monkeypatch.setattr(memory, "available_gb", lambda: 4.0)
    assert worker.flow("arregla", session, runner=runner) is None and not seen
    assert "faltan 2,0" in sink.calls[-1][1][0]


def test_review_does_not_overwrite_a_change_made_after_proposing(tmp_path, rec_sink):
    (tmp_path / "a.txt").write_text("uno\n")
    st = edits.Staging(core.Workspace(tmp_path.resolve()))
    st.stage("a.txt", b"dos\n")
    st.stage("b.txt", b"nuevo\n")
    (tmp_path / "a.txt").write_text("tres\n")
    (tmp_path / "b.txt").write_text("ya estaba\n")
    rec_sink.reply = "t"
    assert edits.review(st) == []
    assert (tmp_path / "a.txt").read_text() == "tres\n" and (tmp_path / "b.txt").read_text() == "ya estaba\n"


def test_review_when_the_file_became_a_folder(tmp_path, rec_sink):
    (tmp_path / "a.txt").write_text("uno")
    st = edits.Staging(core.Workspace(tmp_path.resolve()))
    st.stage("a.txt", b"dos")

    def ask(*a, **k):
        (tmp_path / "a.txt").unlink()
        (tmp_path / "a.txt").mkdir()
        return "s"
    rec_sink.ask = ask
    assert edits.review(st) == [] and (tmp_path / "a.txt").is_dir()


def test_handle_without_a_folder(monkeypatch, rec_sink):
    monkeypatch.setattr(worker, "flow", lambda *a: pytest.fail("no folder"))
    got = []
    monkeypatch.setattr(main, "handle_one", lambda text, session, forced, **k: got.append(forced) or "vale")
    assert main.handle("opencode, arregla esto", agent.Session(), None) is None
    assert any(c[0] == "warn" and "Core" in c[1][0] for c in rec_sink.calls)
    assert main.handle("hola", agent.Session(), "opencode") == "vale" and got == [None]


def test_handle_with_a_folder(monkeypatch, job):
    _, session, *_ = job
    got = []
    monkeypatch.setattr(worker, "flow", lambda task, s: got.append(task) or "hecho")
    assert main.handle("arregla la suma", session, "opencode") == "hecho"
    assert main.handle("pídele a OpenCode que arregle el test", session, None) == "hecho"
    assert got == ["arregla la suma", "Arregle el test"]
    # «Retomar» with OpenCode still picked in the selector: the note answers, not OpenCode
    monkeypatch.setattr(main.projects, "parse", lambda t: "list")
    monkeypatch.setattr(main.projects, "flow", lambda *a: "la nota")
    assert main.handle("¿Por dónde íbamos con Faro?", session, "opencode") == "la nota" and len(got) == 2


def test_profile_and_environment(tmp_path, monkeypatch):
    sb = worker.sandbox_profile(tmp_path, Path.home(), 8080, 5555)
    assert set(__import__("re").findall(r"localhost:(\d+)", sb)) == {"8080", "5555"}
    assert "(deny network*)" in sb and "(deny job-creation)" in sb
    monkeypatch.setenv("MI_TOKEN", "secreto")
    env = worker.environment(tmp_path, Profile("code", "m.gguf", 5.0, 16000, ""))
    assert "MI_TOKEN" not in env and env["HOME"] == str(tmp_path / "home") and '"context": 16000' in env[
        "OPENCODE_CONFIG_CONTENT"]


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("sandbox-exec"), reason="needs sandbox-exec")
def test_real_sandbox(tmp_path):
    w, home = (tmp_path / "w").resolve(), (tmp_path / "home").resolve()
    for d in (w / "obra", w / "home", w / "tmp", home):
        d.mkdir(parents=True)
    (home / "clave").write_text("secreto")
    (w / "obra" / "a").write_text("visible")
    profile = worker.sandbox_profile(w, home, 8080, 5555)

    def run(script):
        return subprocess.run(["sandbox-exec", "-p", profile, "/bin/sh", "-c", script], cwd=w / "obra",
                              capture_output=True, text=True, timeout=20)
    probe = run("/bin/cat a && echo x > b")
    if "sandbox_apply" in probe.stderr:
        pytest.skip("already inside a sandbox")
    assert probe.returncode == 0 and probe.stdout == "visible"
    assert "secreto" not in run(f"/bin/cat '{home}/clave'").stdout
    real = worker.sandbox_profile(w, Path.home(), 8080, 5555)  # preferences go through cfprefsd, outside the cage
    assert subprocess.run(["sandbox-exec", "-p", real, "defaults", "read", "-g"], capture_output=True).returncode != 0
    run(f"echo x > '{tmp_path.resolve()}/fuera'")
    assert not (tmp_path / "fuera").exists()


def test_cancel_kills_the_whole_tree(tmp_path, monkeypatch, rec_sink):
    proc = subprocess.Popen(["/bin/sh", "-c", f"sleep 60 & echo $! > {tmp_path}/pid; wait"], start_new_session=True)
    while not (tmp_path / "pid").exists() or not (tmp_path / "pid").read_text().strip():
        time.sleep(0.05)
    child = int((tmp_path / "pid").read_text())
    (tmp_path / "ev").write_text('{"type":"text"}\nmedia línea')

    def stop():
        raise KeyboardInterrupt
    monkeypatch.setattr(ui, "check_cancel", stop)
    events = []
    with pytest.raises(KeyboardInterrupt):
        try:
            worker._follow(proc, tmp_path / "ev", 1, events.append)
        finally:
            worker.kill_tree([proc.pid])
            proc.wait()
    assert events == [{"type": "text"}]
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    pytest.fail("the grandchild is still alive")
