"""The search, the note reader and the project's folder. All names and texts are made up."""

import json
import os
import subprocess
import types

import pytest
from fastapi.testclient import TestClient

from kibo import projects
from kibo.app import api, chats, find

HEAD = {"Authorization": "Bearer t"}


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def world(tmp_path, monkeypatch):
    vault, extra = tmp_path / "vault", tmp_path / "apuntes"
    vault.mkdir()
    extra.mkdir()
    monkeypatch.setattr(find, "VAULT", vault)
    monkeypatch.setattr(projects, "VAULT", vault)
    monkeypatch.setattr(chats, "ROOT", vault / ".kibo" / "chats")
    monkeypatch.setitem(projects.SETTINGS, "projects",
                        {"notes": [str(vault / "wiki" / "projects"), str(extra)], "folders": {}})
    find._cache.clear()
    return vault, extra


@pytest.fixture
def client():
    return TestClient(api.create_app("t", object()))


def chat(ident, title, text, updated=1.0, archived=False, mode="chat"):
    put(chats.ROOT / mode / f"{ident}.json", json.dumps(
        {"id": ident, "title": title, "updated": updated, "archived": archived,
         "messages": [{"role": "user", "text": text}]}))


def test_groups_order_limits_accents_and_words(world):
    vault, extra = world
    for i in range(7):
        put(vault / "wiki" / "projects" / f"p{i}.md",
            f"---\nupdated: 2026-01-0{i + 1}\n---\n# Huerto {i}\n\n## Próximo paso\n- Regar el melón\n")
    for i in range(12):
        put(vault / "wiki" / "concepts" / f"n{i:02}.md",
            f"---\nupdated: 2026-02-{i + 1:02}\n---\n# Nota {i}\n\nEl **riego** del [[melon|melón]].\n")
    put(extra / "archivo" / "vieja.md", "---\nupdated: 2020-01-01\n---\n# Melón y riego\n\ntexto\n")
    for i in range(9):
        chat(f"{i:012x}", f"Charla {i}", "cómo va el riego del melón", updated=i)
    chat("a" * 12, "Melón con riego", "nada", updated=-1, archived=True, mode="core")
    put(chats.ROOT / "chat" / "roto.json", "{mal")
    put(chats.ROOT / "chat" / "otro.json", '{"title": 1, "messages": 3}')

    got = find.search("MELON rie")
    kinds = [r["kind"] for r in got]
    assert kinds == sorted(kinds, key=["project", "chat", "note"].index)
    assert not [r for r in got if r["kind"] == "project"]  # "rie" is not in them
    got = find.search("melon")
    by = {k: [r for r in got if r["kind"] == k] for k in ("project", "chat", "note")}
    assert [r["id"] for r in by["project"]] == ["p6", "p5", "p4", "p3", "p2"]
    assert by["project"][0]["snippet"] == "Regar el melón"
    assert len(by["chat"]) == 8 and by["chat"][0] == {
        "kind": "chat", "id": "a" * 12, "title": "Melón con riego", "snippet": "nada", "mode": "core",
        "archived": True}
    assert by["chat"][1]["title"] == "Charla 8"
    assert len(by["note"]) == 10 and by["note"][0] == {
        "kind": "note", "id": "1:archivo/vieja.md", "title": "Melón y riego", "snippet": "texto",
        "where": "apuntes/archivo"}
    assert by["note"][1] == {"kind": "note", "id": "vault:wiki/concepts/n11.md", "title": "Nota 11",
                             "snippet": "El riego del melón.", "where": "wiki/concepts"}
    assert not {r["id"] for r in by["note"]} & {f"vault:wiki/projects/p{i}.md" for i in range(2, 7)}
    assert find.search("m") == find.search(" . ") == find.search("melon submarino") == []


def test_long_snippet_and_note(world, client):
    vault, _ = world
    path = put(vault / "diario" / "d.md", "---\nupdated: 2026-03-04\n---\n\n# Día **uno**\n\n"
               + "relleno … " * 40 + "la brújula " + "más " * 60)
    hit = find.search("brujula")[0]
    assert "brújula" in hit["snippet"] and hit["snippet"].startswith("…") and len(hit["snippet"]) <= 142
    got = client.get("/api/note", params={"id": hit["id"]}, headers=HEAD).json()
    assert (got["title"], got["updated"], got["where"]) == ("Día uno", "2026-03-04", "diario")
    assert got["text"].startswith("relleno") and "updated" not in got["text"]
    path.write_text("cambiada: brújula", encoding="utf-8")
    os.utime(path, ns=(1, 1))
    assert find.note(hit["id"])["title"] == "d" and find.search("cambiada")


def test_the_title_is_only_a_heading_on_top(world):
    note = put(find.VAULT / "wiki" / "script.md",
               "Cómo se riega.\n\n```bash\n# abrir el grifo\n./riega\n```\n")
    got = find.note(find.note_id(note))
    assert got["title"] == "script" and "# abrir el grifo" in got["text"]


def test_nothing_forbidden_is_found_or_read(world, client, tmp_path):
    vault, extra = world
    secret = "# zanahoria\n\nzanahoria"
    outside = put(tmp_path / "fuera" / "f.md", secret)
    private = put(vault / "privado" / "s.md", secret)
    for p in ("wiki/privado/a.md", "wiki/x-Privado.md", "wiki/.oculta/a.md", "wiki/.a.md", "suelta.md", "sistema/a.md",
              "wiki/a.txt"):
        put(vault / p, secret)
    for p in ("privado/a.md", ".oculta/a.md", "_plantillas/a.md", "a.txt"):
        put(extra / p, secret)
    (vault / "wiki" / "enlace.md").symlink_to(outside)
    (vault / "wiki" / "enlace-privado.md").symlink_to(private)
    (vault / "wiki" / "enlace-sistema.md").symlink_to(vault / "sistema" / "a.md")
    (vault / "wiki" / "carpeta").symlink_to(outside.parent)
    (extra / "enlace.md").symlink_to(outside)
    (extra / "al-vault.md").symlink_to(private)
    (vault / "wiki" / "projects").mkdir()
    (vault / "wiki" / "projects" / "e.md").symlink_to(private)

    assert find.search("zanahoria") == []
    ids = ["vault:privado/s.md", "vault:wiki/privado/a.md", "vault:wiki/x-Privado.md", "vault:wiki/.oculta/a.md",
           "vault:wiki/.a.md", "vault:suelta.md", "vault:sistema/a.md", "vault:wiki/a.txt", "vault:wiki/enlace.md",
           "vault:wiki/enlace-privado.md", "vault:wiki/enlace-sistema.md", "vault:wiki/carpeta/f.md",
           "vault:wiki/../privado/s.md", "vault:wiki/../sistema/a.md", "vault:wiki/../../fuera/f.md",
           f"vault:{outside}", f"1:{outside}", "1:../fuera/f.md", "1:privado/a.md", "1:.oculta/a.md",
           "1:_plantillas/a.md", "1:a.txt", "1:enlace.md", "1:al-vault.md", "0:e.md", "9:a.md", "vault:", "x",
           "vault:wiki/\0.md", "vault:wiki/" + "a" * 600 + ".md", "vault:wiki/no.md"]
    for ident in ids:
        assert client.get("/api/note", params={"id": ident}, headers=HEAD).status_code == 404, ident


def test_a_notes_folder_holding_the_vault_does_not_open_it(world, monkeypatch, tmp_path):
    vault, _ = world
    put(vault / "sistema" / "a.md", "zanahoria")
    monkeypatch.setitem(projects.SETTINGS, "projects", {"notes": str(tmp_path)})
    assert find.search("zanahoria") == []
    with pytest.raises(KeyError):
        find.note("0:vault/sistema/a.md")


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@example.com", *args],
                   check=True, capture_output=True)


def test_git_and_open(world, client, tmp_path, monkeypatch):
    vault, _ = world
    origin, repo, lone, plain = (tmp_path / n for n in ("origen", "repo", "solo", "llana"))
    plain.mkdir()
    for d in (origin, lone):
        d.mkdir()
        git(d, "init", "-b", "main")
        git(d, "commit", "--allow-empty", "-m", "uno")
    git(tmp_path, "clone", str(origin), str(repo))
    git(repo, "commit", "--allow-empty", "-m", "dos")
    put(repo / "nuevo.txt", "x")
    folders = {"a": str(repo), "b": str(repo), "c": str(lone), "d": str(plain), "e": str(repo)}
    for slug in [*folders, "f"]:
        put(vault / "wiki" / "projects" / f"{slug}.md", f"---\nstatus: {'done' if slug == 'e' else 'active'}\n---\n")
    monkeypatch.setitem(projects.SETTINGS, "projects", {"folders": folders})

    ahead = {"branch": "main", "changed": 1, "unpushed": 1}
    assert client.get("/api/projects/git", headers=HEAD).json() == {
        "a": ahead, "b": ahead, "c": {"branch": "main", "changed": 0, "unpushed": None}}
    assert client.get("/api/projects", headers=HEAD).json()[0]["note"].startswith("vault:wiki/projects/")

    ran = []
    monkeypatch.setattr(api.sys, "platform", "darwin")
    monkeypatch.setattr(api.subprocess, "run", lambda cmd, **k: ran.append(cmd) or types.SimpleNamespace(returncode=0))

    def post(slug, where):
        return client.post(f"/api/projects/{slug}/open", json={"where": where}, headers=HEAD).status_code
    assert post("a", "finder") == post("a", "terminal") == 200
    assert ran == [["open", str(repo)], ["open", "-a", "Terminal", str(repo)]]
    assert (post("f", "finder"), post("zz", "finder"), post("a", "shell")) == (404, 404, 400)
    monkeypatch.setattr(api.sys, "platform", "linux")
    assert post("a", "finder") == 400 and len(ran) == 2
