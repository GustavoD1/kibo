"""Skill «guardar chat en memoria»: raw/chats copy (write once) + wiki draft citing it."""

import pytest

from kibo import __main__ as main
from kibo import agent, router, savechat, skills
from kibo.config import VAULT

TURNS = [("¿Qué hago con el contrato del piso?", "Revisa la cláusula 4 y pide la fianza por escrito."),
         ("Vale, decidido: pido la fianza el lunes", "Apuntado. Pendiente: llamar al casero.")]
NOTE = savechat.ChatNote(title="Contrato del piso", summary="Hablamos del contrato.",
                         decided=["Pedir la fianza por escrito el lunes"], pending=["Llamar al casero [[x]]"])


@pytest.fixture
def clean():
    made = []
    yield made
    for rel in made:
        (VAULT / rel).unlink(missing_ok=True)


@pytest.mark.parametrize("q", ["Guarda este chat en memoria", "guarda la conversación", "save this chat"])
def test_route(q):
    assert router.route(q).skill == "save-chat"


def test_other_saves_keep_their_skill():
    assert router.route("guarda en el wiki que me gusta el té").skill == "write-note"


def test_log_keeps_whole_answers():
    s = agent.Session()
    long = "x" * (agent.TURN_CHARS * 2)
    for i in range(agent.TURNS + 2):
        s.remember(f"q{i}", long)
    assert s.turns and sum(len(a) for _, a in s.turns) <= agent.HISTORY_MAX and len(s.log) == agent.TURNS + 2 and s.log[0] == ("q0", long)


def test_save_writes_raw_once_and_a_cited_draft(monkeypatch, clean):
    monkeypatch.setattr(skills, "local_structured", lambda prompt, typ, max_tokens=0: NOTE)
    raw, wiki, err = savechat.save(TURNS)
    clean += [raw, wiki]
    assert raw.startswith("raw/chats/") and raw.endswith("-que-hago-con-el-contrato-del-piso.md") and not err
    text = (VAULT / raw).read_text()
    assert "## Tú\n¿Qué hago con el contrato del piso?" in text and "Llamar al casero" not in text.split("---")[1]
    page = (VAULT / wiki).read_text()
    assert wiki == f"wiki/syntheses/chat-{raw[10:-3]}.md"
    assert f'sources: ["[[{raw[:-3]}]]"]' in page and "status: draft" in page
    assert "- Pedir la fianza por escrito el lunes" in page and "- Llamar al casero x" in page
    raw2, wiki2, _ = savechat.save(TURNS)  # same chat, same day: a second copy, the first is untouched
    clean += [raw2, wiki2]
    assert raw2 == raw[:-3] + "-2.md" and (VAULT / raw).read_text() == text


def test_secret_is_not_copied():
    with pytest.raises(ValueError, match="secreto"):
        savechat.save([("mi clave es sk-ant-api03-" + "a" * 40, "vale")])


def test_empty_chat():
    with pytest.raises(ValueError):
        savechat.save([])


def test_model_failure_keeps_the_raw_copy(monkeypatch, clean):
    def boom(*a, **k):
        raise RuntimeError("sin memoria")
    monkeypatch.setattr(skills, "local_structured", boom)
    raw, wiki, err = savechat.save(TURNS)
    clean.append(raw)
    assert wiki is None and err == "sin memoria" and (VAULT / raw).exists()


def test_handle_one_runs_the_skill(monkeypatch, clean, capsys):
    monkeypatch.setattr(skills, "local_structured", lambda prompt, typ, max_tokens=0: NOTE)
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    s = agent.Session(log=list(TURNS))
    out = main.handle_one("guarda este chat en memoria", s, None)
    raw = next(w for w in out.split() if w.startswith("raw/chats/"))
    wiki = next(w for w in out.split() if w.startswith("wiki/"))
    clean += [raw, wiki]
    assert (VAULT / raw).exists() and (VAULT / wiki).exists()


def test_handle_one_with_nothing_to_save(capsys):
    assert main.handle_one("guarda este chat", agent.Session(), None) is None
    assert "nada que guardar" in capsys.readouterr().out
