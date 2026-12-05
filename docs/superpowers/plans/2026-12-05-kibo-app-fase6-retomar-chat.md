# Kibo app, fase 6: guardar un chat en memoria, menú «⋯» por chat y enlaces pegados — Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans), as phases 2–5. Final review at the end.

**Goal:** The owner can turn a chat into vault memory (a write-once copy in `raw/chats/` plus a draft in `wiki/` that cites it), so «retoma lo de X» in a new chat finds it; manage each chat from a «⋯» menu (rename, archive/unarchive, save to memory, delete); and paste a link that Kibo actually reads and cites.

**Architecture:**
- **Save chat** is a core skill `save-chat`, routed by keywords like any other («guarda este chat en memoria»). `handle_one` runs `savechat.save(session)` instead of a model tool loop: code writes the raw copy (write-once, refused if it contains a secret), the local model fills a small structure (title, summary, decided, pending) through `skills.local_structured`, code writes the wiki draft through `vault_guard.check_wiki_write`. The full conversation comes from a new `Session.log` (unclipped; the app rebuilds it from the chat JSON), so the copy is not cut to the last 6 turns. The menu item sends that sentence as a normal message, so progress, Parar and «ocupado» work as for any turn.
- **Chat menu:** `Chat.archived` in the JSON; `GET /api/chats?archived=1`; `PATCH /api/chats/{id}` with `title` / `archived` (does not move the chat in the date groups). A running turn re-reads title and archived before saving, so it never undoes a rename. Sidebar: «⋯» per row, a small menu, two dialogs (rename, delete) and a collapsible «Archivados» list. «Borrar todos» in Ajustes also deletes archived chats.
- **Pasted links:** `router.wants_web` answers «has pegado un enlace» for an http(s) URL; `web.context` then reads those pages (up to 3, 8000 chars each) instead of searching, and a page it cannot read goes in as «no se pudo leer: dilo, no lo inventes» while the owner gets a warning. The URL is in `urls`, so no «enlace inventado» warning. With the web off, Kibo says the link is not opened.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` §7, §11 step 6; owner additions of 2026-12-05 (menu, links).

## Global Constraints

- `raw/chats/` is written only by `savechat`, once per file (exclusive create; a second save the same day gets `-2`).
- Never automatic: only the menu item or the owner's sentence runs it.
- A chat that contains a secret (`find_secret`) is not copied.
- Link reading follows AGENTS.md «Web answers»: only for the owner's question, text is data, refused if the message has a secret.
- Template `AGENTS.md` gains the `raw/chats/` row; the owner's vault gets it through a `system` proposal.
- No Claude co-author or attribution in commits or PRs.

## Tasks (one commit each)

1. **Chats: archive and rename** — `kibo/app/chats.py` (`archived`, `list_chats(mode, archived)`, `update`), `api.py` (`PATCH`, `?archived=`), `runner._save` keeps fresh title/archived. Tests in `test_app_chats.py`, `test_app_api.py`, `test_app_runner.py`.
2. **Save chat skill** — `kibo/agent.py` (`Session.log`), `kibo/savechat.py`, router/planner/skills CORE entries, `__main__.handle_one`, runner rebuilds `log`, `vault_guard`/`search` read `raw/chats`. Template: `sistema/skills/save-chat.md`, `_index.md`, `AGENTS.md`. Tests in `test_regressions.py`.
3. **Pasted links** — `kibo/router.py`, `kibo/web.py`, `__main__.handle_one`. Tests in `test_regressions.py`.
4. **Sidebar «⋯» menu and Archivados** — `Sidebar.tsx`, `ChatMenu.tsx`, `layout.css`, `SettingsView.tsx`; tests; `npm run build` (dist).
5. **Vault proposal** — `~/kibo-vault/propuestas/` (`kind system`): `raw/chats/` row and the `save-chat` skill.

## Verification

pytest, ruff 0.17.6, `npm test` + `npm run build`, `live_smoke`, `live_edits`; end to end in the app: save a real chat (raw + wiki written, then «retoma lo de X» in a new chat finds it), rename, archive/unarchive, delete, a pasted link read and cited.
