import json
from types import SimpleNamespace

import pytest

from kibo.app import chats


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(chats, "ROOT", tmp_path / "chats")
    return tmp_path / "chats"


def test_roundtrip_and_title():
    c = chats.new("chat", folder="wiki")
    assert len(c.id) == 12 and c.title == "Nuevo chat"
    c.messages = [{"role": "user", "text": "  " + "x" * 80, "files": [], "meta": {}}]
    c.turns = [["a", "b"]]
    chats.save(c)
    got = chats.load(c.id)
    assert got.title == "x" * 60 and got.turns == [["a", "b"]] and got.folder == "wiki"
    got.title = "Mío"
    chats.save(got)
    assert chats.load(c.id).title == "Mío"


def test_list_sorted_filtered_and_corrupt(root, caplog, monkeypatch):
    ticks = iter(range(1000, 2000))
    monkeypatch.setattr(chats, "time", SimpleNamespace(time=lambda: next(ticks)))
    a, b, k = chats.new("chat"), chats.new("chat"), chats.new("core")
    for c in (a, b, k):
        chats.save(c)
    (root / "chat" / "badbadbadbad.json").write_text("{nope")
    out = chats.list_chats("chat")
    assert [x["id"] for x in out] == [b.id, a.id]
    assert set(out[0]) == {"id", "title", "updated", "folder", "archived"}
    assert [x["id"] for x in chats.list_chats("core")] == [k.id]
    assert "badbadbadbad" in caplog.text
    with pytest.raises(ValueError):
        chats.list_chats("otro")


def test_bad_ids_and_modes():
    for bad in ("../../x", "short", "ZZZZZZZZZZZZ"):
        for fn in (chats.load, chats.delete):
            with pytest.raises(KeyError):
                fn(bad)
        with pytest.raises(KeyError):
            chats.add_file(bad, "a", b"1")
    with pytest.raises(KeyError):
        chats.load("0" * 12)
    with pytest.raises(ValueError):
        chats.new("otro")


def test_files_and_delete(root):
    c = chats.new("core")
    chats.save(c)
    assert chats.add_file("x" * 0 + "abcdef012345", "../../etc/passwd", b"1") == "passwd"
    assert (root / "files" / "abcdef012345" / "passwd").read_bytes() == b"1"
    assert chats.add_file("abcdef012345", "..\\a.txt", b"1") == "a.txt"
    assert chats.add_file("abcdef012345", "a.txt", b"2") == "a-1.txt"
    assert chats.add_file("abcdef012345", "a.txt", b"3") == "a-2.txt"
    assert chats.add_file("abcdef012345", "..", b"3") == "archivo"
    n = chats.usage_bytes()
    chats.add_file(c.id, "f.bin", b"12345")
    assert chats.usage_bytes() == n + 5
    chats.delete(c.id)
    assert not (root / "files" / c.id).exists()
    with pytest.raises(KeyError):
        chats.load(c.id)


def test_notice():
    assert chats.notice_due() is True
    chats.mark_notice_seen()
    assert chats.notice_due() is False
    json.dumps(chats.new("chat").__dict__)


def test_load_corrupt_or_odd_json_is_keyerror(root):
    (root / "chat").mkdir(parents=True)
    (root / "chat" / "aaaaaaaaaaaa.json").write_text("{nope")
    (root / "chat" / "bbbbbbbbbbbb.json").write_text('{"id": "bbbbbbbbbbbb"}')
    for i in ("aaaaaaaaaaaa", "bbbbbbbbbbbb"):
        with pytest.raises(KeyError):
            chats.load(i)


def test_rename_and_archive_keep_the_date(root, monkeypatch):
    ticks = iter(range(1000, 2000))
    monkeypatch.setattr(chats, "time", SimpleNamespace(time=lambda: next(ticks)))
    a, b = chats.new("chat"), chats.new("chat")
    for c in (a, b):
        chats.save(c)
    before = chats.load(a.id).updated
    chats.update(a.id, title="  Contrato   del piso ")
    assert chats.load(a.id).title == "Contrato del piso" and chats.load(a.id).updated == before
    chats.update(a.id, archived=True)
    assert [x["id"] for x in chats.list_chats("chat")] == [b.id]
    assert [(x["id"], x["archived"]) for x in chats.list_chats("chat", archived=True)] == [(a.id, True)]
    chats.update(a.id, archived=False)
    assert {x["id"] for x in chats.list_chats("chat")} == {a.id, b.id}
    for bad in ("", "   ", "x" * 121):
        with pytest.raises(ValueError):
            chats.update(a.id, title=bad)
    with pytest.raises(KeyError):
        chats.update("000000000000", title="x")


def test_old_json_without_archived_loads(root):
    c = chats.new("chat")
    chats.save(c)
    p = root / "chat" / f"{c.id}.json"
    d = json.loads(p.read_text())
    del d["archived"]
    p.write_text(json.dumps(d))
    assert chats.load(c.id).archived is False and chats.list_chats("chat")[0]["id"] == c.id
