"""GGUF models run on llama-server: its command line, /health, and «downloaded» meaning the file is there."""

from dataclasses import replace

import pytest

from kibo import agent, server
from kibo.config import PROFILES, Profile
from kibo.router import Route


def gguf(path, **kw):
    return Profile("code", str(path), 7.0, 32768, "", label="Arbusto", **kw)


def test_engine_and_downloaded(tmp_path):
    f = tmp_path / "m.gguf"
    assert gguf(f).engine == "gguf" and PROFILES["diario"].engine == "mlx"
    assert not server.downloaded(str(f))  # a missing path is not a Hugging Face repo id
    f.write_bytes(b"x")
    assert server.downloaded(str(f))


def test_argv_and_health(tmp_path, monkeypatch):
    calls, urls, stopped = [], [], []

    class Proc:
        pid = 4242

        def __init__(self, argv, **kw):
            calls.append(argv)

        def poll(self):
            return None

    monkeypatch.setattr(server, "STATE_DIR", tmp_path)
    monkeypatch.setattr(server, "STATE", tmp_path / "server.json")
    monkeypatch.setattr(server, "LOG", tmp_path / "server.log")
    monkeypatch.setattr(server.subprocess, "Popen", Proc)
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(server, "stop", lambda: stopped.append(1))
    monkeypatch.setattr(server.shutil, "which", lambda name: "/x/llama-server")
    monkeypatch.setattr(server.urllib.request, "urlopen", lambda url, timeout: urls.append(url))
    model = tmp_path / "m.gguf"
    server.ensure(gguf(model))
    assert calls[0] == ["/x/llama-server", "-m", str(model), "--host", "127.0.0.1", "--port", "8080", "-c", "32768",
                        "-ngl", "99", "--jinja", "-np", "1", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                        "--cache-ram", "2048"]
    assert urls == ["http://127.0.0.1:8080/health"] and stopped == [1]
    monkeypatch.setattr(server.shutil, "which", lambda name: None)
    monkeypatch.setattr(server.os.path, "exists", lambda p: False)
    with pytest.raises(RuntimeError, match="brew install llama.cpp"):
        server.ensure(gguf(model))
    assert stopped == [1]  # the loaded model was not stopped


def test_forced_model_that_does_not_fit_says_how_much_is_missing(tmp_path, monkeypatch):
    f = tmp_path / "m.gguf"
    f.write_bytes(b"x")
    monkeypatch.setitem(PROFILES, "code", gguf(f))
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(agent.memory, "available_gb", lambda: 6.7)
    note = agent.choose_profile(Route("query-vault", "routine", False, []), "code").note
    assert "faltan 1,3 GB" in note
    monkeypatch.setitem(PROFILES, "code", replace(gguf(f), model=str(tmp_path / "no.gguf")))
    assert "no encuentro el archivo" in agent.choose_profile(Route("q", "routine", False, []), "code").note


def _agy_run(monkeypatch, stdout, rc=0, sandbox="/usr/bin/sandbox-exec"):
    from kibo import executors
    seen = {}

    def run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return executors.subprocess.CompletedProcess(argv, rc, stdout, "")

    monkeypatch.setattr(executors.shutil, "which", lambda n: sandbox if n == "sandbox-exec" else f"/x/{n}")
    monkeypatch.setattr(executors.subprocess, "run", run)
    ex = executors.Executor("gemini", "agy-cli", "Gemini", model="rapido")
    return lambda: executors.run(ex, "hola"), seen


def test_agy_json_after_a_warning_line(monkeypatch):
    monkeypatch.setenv("MI_TOKEN", "secreto")
    out = ('warning: algo\n{"status":"SUCCESS","response":"Lisboa\\n","usage":{"output_tokens":43,'
           '"total_tokens":12232}}')
    go, seen = _agy_run(monkeypatch, out)
    text, usage = go()
    assert text == "Lisboa" and (usage.tokens, usage.output, usage.model, usage.estimated) == (12232, 43, "rapido",
                                                                                              False)
    argv = seen["argv"]
    assert argv[:2] == ["/usr/bin/sandbox-exec", "-p"] and "(deny file-read*" in argv[2] and "--mode" not in argv
    assert argv[-2:] == ["--model", "rapido"] and "no crees planes" in argv[5]
    assert seen["kw"]["stdin"] == -3 and "MI_TOKEN" not in seen["kw"]["env"]  # DEVNULL
    for rule in ("(deny file-write*)", "(deny lsopen)", "(deny appleevent-send)", "(deny job-creation)", "/private/tmp"):
        assert rule in argv[2]


def test_photos_never_go_to_llama_server(monkeypatch, tmp_path):
    f = tmp_path / "qwen3.5.gguf"
    f.write_bytes(b"x")
    monkeypatch.setattr(server, "stop", lambda *a, **k: pytest.fail("stopped the loaded model"))
    with pytest.raises(RuntimeError, match="fotos"):
        server.ensure(gguf(f), vision=True)


@pytest.mark.parametrize("stdout,rc", [('{"status":"SUCCESS","response":""}', 0), ('{"status":"ERROR"}', 0),
                                       ("no es json", 0), ('{"status":"SUCCESS","response":"a"}', 1)])
def test_agy_failures(monkeypatch, stdout, rc):
    go, _ = _agy_run(monkeypatch, stdout, rc)
    with pytest.raises(RuntimeError):
        go()


def test_agy_needs_the_sandbox(monkeypatch):
    go, seen = _agy_run(monkeypatch, "", sandbox=None)
    with pytest.raises(RuntimeError, match="sandbox-exec"):
        go()
    assert not seen
