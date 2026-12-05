# Kibo app, fase 3: interfaz — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The web interface of the Kibo app (Chat, Core, Skills, Planes, Propuestas, Ajustes), served by `kibo serve` from `kibo/app/web/dist/`, plus the few backend routes it needs.

**Architecture:** React + TypeScript + Vite in `kibo/app/web/`. The built `dist/` is committed, so `uv tool install git+…` works without Node, and CI fails if `dist/` is out of date. The UI talks to the existing REST API (`kibo/app/api.py`) with the token from `?t=` and renders the event stream from `/api/events` (event shapes in `kibo/app/sink.py`). There is no UI library: house components, CSS variables for the two colour schemes, and inline SVG line icons.

**Tech Stack:** Python 3.13 + FastAPI (backend), React 19, TypeScript 5, Vite, react-markdown + remark-gfm, Vitest + Testing Library (jsdom).

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md`, §5 (events, Stop), §6 (screens, including «Aspecto y Ajustes»), §7 (saved chats) and §9 (dev mode). Visual reference: `.superpowers/brainstorm/91638-1796428201/content/aspecto-v2.html` (git-ignored; colours and icons are copied into the spec).

## Global Constraints

- **Style A only, in two schemes.** Dark: `#232836` bg, `#1c202b` sidebar, `#2b3140` surfaces, `#3b4252` owner bubble, `#e7e9ef` text, jade `#4fd1a5`, red `#e5484d`. Light: `#f4f6f2` bg, `#e7ebe4` sidebar, white surfaces, `#1f2430` text, jade text `#17795a`, red `#c8373c`.
- **Line icons:** stroke 1.6, round caps and joins. Never emojis in the chrome (👍/👎 are icons too).
- **Composer:** attach (also by drag and drop), mic, send. Send becomes Parar while a turn runs. There is no internet button and no `/` button; typing `/` opens the command menu.
- **Ajustes:** Apariencia (Automático/Claro/Oscuro), Buscar en internet cuando haga falta, Versión de Kibo with «Buscar actualizaciones», Leer en voz alta, Mostrar cómo decido, and chat storage with «Borrar todos».
- **Text:** all UI copy in Spanish, sentence case, plain verbs, no all-caps labels.
- **Security:** the token is never shown in the UI and never written to logs. Every request sends it as a header. The WebSocket uses `?t=`.
- **Accessibility:** visible keyboard focus, `prefers-reduced-motion` stops the ribbon, every icon button has an `aria-label`, and text contrast is AA in both schemes.
- **No Claude co-author trailer** in commits (owner rule for this repo).
- **Tests:** CI keeps the fast tests green. Engine-touching tasks also keep `tests/live_smoke.py` 16/16 and `tests/live_edits.py` 8/8.
- **Not in this phase:** native folder picker, window, Dock and global shortcut (phase 4); `.dmg` (phase 5). In this phase, Core takes a typed folder path.

## Review Focus

1. **The WebSocket drops mid-turn** (laptop sleep, server restart). On reconnect the UI replays the events it missed and the turn still ends cleanly. Tested in T2 (`test_ws_replays_since`) and T4 (`reconnects and replays`).
2. **A question is pending when the owner switches chat or presses Parar.** The question card disappears, and the next send is not refused as busy. Tested in T5 (`question cancelled on stop`).
3. **An upload over 50 MB or of an unknown type.** The owner sees the server's Spanish message inline, the composer stays usable, and other attachments are unaffected. Tested in T6 (`rejects big file inline`).
4. **«Buscar actualizaciones» with no network, or with GitHub rate-limited.** A clear Spanish message appears and nothing is installed. Tested in T1 (`test_version_offline`).
5. **Theme «Automático» while macOS switches appearance.** The UI follows live, with no reload. Tested in T3 (`follows system scheme live`).

---

### Task 1: backend — settings, web toggle, version check and update

**Files:**
- Modify: `kibo/app/api.py` (routes), `kibo/app/runner.py` (`settings`)
- Create: `kibo/app/update.py`
- Test: `tests/test_app_settings.py`

**Interfaces:**
- Produces:
  - `GET /api/settings` → `{"model": str, "speak": bool, "details": bool, "web": bool}`
  - `POST /api/settings` also accepts `web: bool | None`. It writes `[web] enabled` in `VAULT/kibo.toml` and sets `config.WEB_ANSWERS` for the running process.
  - `update.write_web(enabled: bool, path: Path) -> None` edits only the `enabled` line inside `[web]`, adds the section if missing, and keeps every other line and comment as it was.
  - `update.latest() -> str` returns the `tag_name` of `https://api.github.com/repos/GustavoD1/kibo/releases/latest` without the leading `v`. It uses `urllib`, a 10 s timeout and no credentials, and raises `RuntimeError("No he podido consultar GitHub: …")`.
  - `GET /api/version` → `{"installed": "0.2.0", "latest": "0.3.0" | null, "newer": bool, "dev": bool, "error": str | null}`. When `dev` is true it never calls GitHub.
  - `POST /api/update {"version": "0.3.0"}` runs `uv tool install --python 3.13 --force git+https://github.com/GustavoD1/kibo@v0.3.0` (timeout 600 s) and returns `{"ok": bool, "message": str}`. It answers 400 when `dev` is true or when the version does not match `^\d+\.\d+\.\d+$`.

- [ ] **Step 1: Write the failing tests:**
  - `test_get_settings`: the shape and types match the Produces line above.
  - `test_web_toggle_writes_toml`: a toml with a comment plus `[web]\nenabled = true` becomes `enabled = false`, and the comment survives. A toml without `[web]` gets the section appended. `config.WEB_ANSWERS` is false afterwards.
  - `test_version_newer`: with `update.latest` monkeypatched to `"9.9.9"`, `newer` is true. With the installed version, `newer` is false.
  - `test_version_offline`: `latest` raises, so the response is 200 with `latest: null` and `error` containing «GitHub».
  - `test_version_dev_skips_github`: with `_editable` true, `latest` is never called.
  - `test_update_runs_uv`: `subprocess.run` is monkeypatched, and the argv equals the exact list above.
  - `test_update_refuses_bad_version_and_dev`: `"1.2"` and `"1.2.3;rm"` get 400, and dev mode gets 400.
- [ ] **Step 2: Run** `uv run pytest tests/test_app_settings.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Compare versions as int tuples. The `uv` path is `shutil.which("uv") or "uv"`. Update `kibo/app/api.py`'s `Settings` model and add the routes on the authed router.
- [ ] **Step 4: Run** `uv run pytest -q` and `uvx ruff@0.17.6 check .`. Expected: all pass.
- [ ] **Step 5: Commit** `app: settings, web toggle, version check and update routes`.

### Task 2: backend — Core file tree, per-chat feedback, WebSocket replay

**Files:**
- Modify: `kibo/app/api.py`, `kibo/__main__.py` (`record_feedback`), `kibo/app/runner.py` (folder access)
- Test: `tests/test_app_api.py`, `tests/test_regressions.py`

**Interfaces:**
- Produces:
  - `GET /api/chats/{id}/tree` → `{"root": str, "files": [str]}`. These are the folder's relative paths, the ones the engine's workspace lists, limited to 2000 entries. A non-core chat gets 400.
  - `record_feedback(text, sentiment, request: str | None = None)`: when `request` is given, it attaches to the newest action row whose `request` starts with the first 150 characters of it. Otherwise it behaves as today.
  - `POST /api/chats/{id}/feedback {"sentiment", "text", "index": int}`: `index` is the position of the Kibo message in `chat.messages`. The backend passes the preceding user message's text as `request`.
  - Every emitted event gets `"seq": int`, increasing per server. The server keeps the last 500. `GET /api/events?t=…&since=N` first sends every kept event with `seq > N`, then the live stream.
- [ ] **Step 1: Write the failing tests:**
  - `test_tree_lists_core_folder` (via the `django` fixture folder): it contains `manage.py`.
  - `test_tree_refuses_chat_mode`: a chat-mode chat gets 400.
  - `test_feedback_uses_that_chat_message`: two log rows with different requests; feedback on the first chat's message is attached to its own row's ts. Check it through the `log_action.py feedback --ref` argv, with a monkeypatched `subprocess.run`.
  - `test_ws_replays_since`: emit 3 events, then connect with `since=1`. The first two frames received have seq 2 and 3.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** Use a `collections.deque(maxlen=500)` filled in the same place that fans events out. Seq assignment and the deque append happen under one lock.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `app: core file tree, feedback on the right answer, event replay after reconnect`.

### Task 3: web scaffold, theme, icons, API and event clients, CI check

**Files:**
- Create: `kibo/app/web/{package.json,tsconfig.json,vite.config.ts,index.html}`, `kibo/app/web/src/{main.tsx,App.tsx,theme.css,theme.ts,icons.tsx,api.ts,events.ts}`, `kibo/app/web/src/*.test.ts(x)`
- Modify: `.github/workflows/ci.yml` (job `web`), `.gitignore` (`kibo/app/web/node_modules/`), `pyproject.toml` (ship `kibo/app/web/dist/**` in the wheel), `kibo/app/web/index.html` (replaced by Vite's)
- Build output: `kibo/app/web/dist/` (committed)

**Interfaces:**
- Produces:
  - `theme.ts`: `type Appearance = "auto" | "light" | "dark"`, `getAppearance(): Appearance` (localStorage `kibo.appearance`, default `"auto"`), `setAppearance(a)`, and `applyTheme(a)`. `applyTheme` sets `data-theme="light"|"dark"` on `<html>` and follows `matchMedia("(prefers-color-scheme: dark)")` changes while `auto`.
  - `theme.css`: CSS variables `--bg --side --surface --bubble --line --line2 --txt --soft --dim --jade --jade-ink --red --on-jade` for `[data-theme=dark]` and `[data-theme=light]`, with the values in Global Constraints.
  - `icons.tsx`: `<Icon name="clip|mic|up|stop|plus|skill|plan|inbox|gear|sound|chev|copy|good|bad|photo|note|folder|undo|x" />`. The paths are copied from the mockup's `<symbol>`s; `stop` is a rounded square, `folder`, `undo` and `x` are new in the same style. `aria-hidden` unless `label` is given.
  - `api.ts`: `api<T>(path, init?) => Promise<T>`. It adds `Authorization: Bearer <token>` and throws `ApiError {status, detail}` with the server's `detail`. The token is read once from `?t=` into `sessionStorage` and removed from the visible URL with `history.replaceState`.
  - `events.ts`: `connectEvents(onEvent: (e: KiboEvent) => void): () => void` reconnects with backoff (0.5 s → 5 s) and `since=<last seq>`. `KiboEvent` is a discriminated union of every type emitted in `kibo/app/sink.py` and `kibo/app/runner.py` (`thinking`, `thinking_end`, `answer`, `info`, `warn`, `error`, `ok`, `step`, `panel`, `say`, `question`, `voice_text`, `done`, …). The implementer greps both files for the complete list.
- [ ] **Step 1: Scaffold** with `npm create vite@latest` (react-ts), then add `react-markdown`, `remark-gfm`, `vitest`, `@testing-library/react` and `jsdom`. Set Vite's `build.outDir` to `dist` and `base: "./"`. In dev mode, proxy `/api` to `KIBO_API` (env) on the dev server.
- [ ] **Step 2: Write the failing tests:**
  - `theme.test.ts` — `follows system scheme live`: under `auto`, flipping a mocked `matchMedia` changes `data-theme` without a reload, and `light`/`dark` ignore it.
  - `api.test.ts`: the header is sent, `?t=` is stripped from the URL, and a 409 throws `ApiError` with the Spanish detail.
  - `events.test.ts` — `reconnects and replays`: a mock WebSocket closes, the next URL carries `since=<last seq>`, and duplicate seqs are dropped.
- [ ] **Step 3: Run** `npm test --prefix kibo/app/web`. Expected: FAIL.
- [ ] **Step 4: Implement** these modules and an `App` that only renders the theme background. `main.tsx` calls `applyTheme(getAppearance())`.
- [ ] **Step 5: Run** `npm test` and `npm run build`, then `uv run kibo serve` and open the printed URL. Expected: tests pass, and the page renders in the dark or light background.
- [ ] **Step 6: CI.** Add a `web` job: `actions/setup-node` with Node 22, `npm ci`, `npm test`, `npm run build`, `git diff --exit-code kibo/app/web/dist`. Check that `uv build` puts `kibo/app/web/dist/index.html` in the wheel (`unzip -l dist/*.whl | grep web/dist/index.html`).
- [ ] **Step 7: Commit** `web: scaffold, themes, line icons, API and event clients, CI build check`.

### Task 4: app shell — sidebar and top bar

**Files:**
- Create: `kibo/app/web/src/{store.ts,Sidebar.tsx,TopBar.tsx,layout.css}` and tests
- Modify: `App.tsx`

**Interfaces:**
- Consumes: `api`, `connectEvents`, `Icon`, theme variables.
- Produces:
  - `store.ts`: `useKibo()` is a context with `mode: "chat"|"core"`, `chats`, `currentChat`, `view: "chat"|"skills"|"plans"|"proposals"|"settings"`, `turn: {id, events: KiboEvent[], running}`, `status` and `pendingProposals: number`. The reducer is pure: `reduce(state, action)`.
  - `Sidebar`: logo (inline SVG of the B ninja from the mockup) with the name Kibo; Chat | Core segmented control; «Nuevo chat» («Nueva sesión en carpeta…» in Core); Skills, Planes, Propuestas with the pending count; chats grouped by Hoy, Ayer, Esta semana and Antes (by folder in Core); and a footer with Ajustes and «Chats: 3,2 MB». The active chat has the red ribbon marker.
  - `TopBar`: model selector (Auto, Apple and the configured profiles; it sends `POST /api/settings {model}`), loaded model plus free RAM from `GET /api/status` (polled every 10 s), and a «Leer en voz alta» toggle.
- [ ] **Step 1: Write the failing tests:**
  - `store.test.ts`: the reducer groups chats by date with a fixed clock, switching mode keeps a separate list, and `done` clears `running`.
  - `Sidebar.test.tsx`: the active chat has `aria-current="page"`, the proposals count renders, and Core shows «Nueva sesión en carpeta…».
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` and `npm run build`. Expected: pass.
- [ ] **Step 5: Commit** `web: sidebar and top bar`.

### Task 5: chat thread — messages, answers, live events, questions, Parar

**Files:**
- Create: `kibo/app/web/src/{Thread.tsx,Message.tsx,LiveTurn.tsx,QuestionCard.tsx,thread.css}` and tests

**Interfaces:**
- Consumes: the `store` turn events, and `api` for `/answer`, `/stop` and `/chats/{id}/feedback`.
- Produces:
  - The owner's messages render in a bubble on the right, with attachment chips (photos as thumbnails from `GET /api/chats/{id}/files/{name}`; add that route in this task if missing, reusing chats' path checks).
  - Kibo's answers render as markdown (react-markdown + remark-gfm) with no bubble. The meta line shows `model_label · N,N s`, a photo marker when `extra` mentions foto, sources as jade note chips, URLs as links, warnings in red text, and the actions 👍 (good), 👎 (bad) and Copiar. 👍/👎 open a one-line text field («¿Qué te ha gustado?» / «¿Qué cambio?») and post feedback with the message `index`.
  - `LiveTurn` renders the running turn's events in order: `thinking` (ribbon with text), `info`/`ok`/`warn`/`error`/`step`/`say` lines, `panel` cards (with `kind="diff"` handed to T7's `DiffCard` once it exists, plain `<pre>` until then), and the final `answer`.
  - `QuestionCard`: the question text, and either one button per option (key + label, with the default highlighted) or a text field when `options` is null. It posts `/answer {id, value}`.
  - The first saved chat shows the one-time notice from `GET /api/chats-usage` (`notice_due`): «Tus chats se guardan solo en este Mac.» with «Entendido» (it posts `/chats-notice-seen`) and «Ver en Ajustes».
- [ ] **Step 1: Write the failing tests:**
  - `Message.test.tsx`: the markdown renders, `model_label` and seconds use a comma decimal (`9,5 s`), and Copiar writes to the clipboard.
  - `QuestionCard.test.tsx`: option buttons post their key, and a null `options` shows a text field.
  - `LiveTurn.test.tsx` — `question cancelled on stop`: after `done {stopped: true}` the question card is gone and the composer is enabled.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` and `npm run build`. Expected: pass.
- [ ] **Step 5: Commit** `web: chat thread with live turns, questions and feedback`.

### Task 6: composer — text, attachments, mic, `/` menu, send and Parar

**Files:**
- Create: `kibo/app/web/src/{Composer.tsx,SlashMenu.tsx,composer.css}` and tests

**Interfaces:**
- Consumes: `api` for `/chats/{id}/files/{name}` (PUT, raw body), `/chats/{id}/messages`, `/voice`, `/stop` and `/commands?folder=0|1`.
- Produces:
  - Enter sends and Shift+Enter adds a new line. A new chat is created on first send (`POST /chats`).
  - Attach button plus drag and drop over the thread. Files upload as chips with progress and can be removed before sending. A rejected upload shows the server's `detail` on that chip.
  - Mic: `POST /voice`. While recording the mic icon pulses red (static with reduced motion), and the `voice_text` event fills the box without sending.
  - `/` at the start opens `SlashMenu`, which filters `GET /commands` as you type. Arrow keys and Enter pick an entry, Esc closes, and skills are marked as skills.
  - While `turn.running`, send becomes Parar (icon `stop`) and posts `/stop`.
- [ ] **Step 1: Write the failing tests:**
  - `SlashMenu.test.tsx`: typing `/pl` keeps `/plan`, Enter inserts it, Esc closes.
  - `Composer.test.tsx`: `rejects big file inline` (a 413 detail appears on the chip and the other chips stay), Enter sends with the uploaded names, and Parar posts `/stop` while running.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` and `npm run build`. Expected: pass.
- [ ] **Step 5: Commit** `web: composer with attachments, voice, slash menu and stop`.

### Task 7: Core mode — folder, file tree, diff cards, undo, plan

**Files:**
- Create: `kibo/app/web/src/{CoreView.tsx,FileTree.tsx,DiffCard.tsx,core.css}` and tests

**Interfaces:**
- Consumes: `GET /chats/{id}/tree`, `POST /chats {mode:"core", folder}`, and the `panel kind="diff"` and `question` events.
- Produces:
  - «Nueva sesión en carpeta…» asks for a folder path in a small dialog. A bad folder shows the 400 detail there.
  - The top bar in Core shows the folder name and «Deshacer último cambio» (it sends `/deshacer`) plus a Plan button that puts `/plan ` in the composer.
  - `FileTree` on the right is refreshed after each `done`. Files in an answer's `changes` (`+`, `~` or `-` prefix) are marked created, changed or deleted.
  - `DiffCard`: a `panel kind="diff"` followed by its `question` renders as one card. Diff lines are coloured (+ jade, − red), and the buttons are Aplicar (`s`), Rechazar (`n`) and Aplicar todos (`t`, only when offered).
- [ ] **Step 1: Write the failing tests:**
  - `DiffCard.test.tsx`: a diff panel plus a question with three options renders three buttons, and Aplicar posts `s`.
  - `FileTree.test.tsx`: `~app/views.py` is marked changed.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` and `npm run build`. Expected: pass.
- [ ] **Step 5: Commit** `web: core mode with file tree and diff cards`.

### Task 8: Skills, Planes, Propuestas

**Files:**
- Create: `kibo/app/web/src/{SkillsView.tsx,SkillForm.tsx,PlansView.tsx,ProposalsView.tsx,library.css}` and tests

**Interfaces:**
- Consumes: `GET /skills` (`{proposed, mine, core}`), `POST /skills` (draft), `GET /plans`, `GET /proposals` and `POST /proposals/decide`. Read `kibo/app/library.py` for the entry fields.
- Produces:
  - Skills shows three groups: «Propuestas por Kibo» (Instalar posts the draft, Ver opens it read-only, Descartar rejects its proposal through `/proposals/decide`), «Tuyas» and «De Kibo» (no delete).
  - «Añadir skill» opens a dialog with two tabs. «Manual» is a form with the `SkillDraft` fields (read `kibo/skills.py`; tools come from a checkbox list of `planner.TOOL_DESC`, so add `GET /api/tools` if missing) and a single Guardar button that shows `skills.validate` errors inline. «Con Kibo» starts a new chat with `/crear-skill ` in the composer (check the command name in `commands_app`).
  - Planes lists each plan with its step states. Seguir, Cambiar and Descartar each open a chat and send `/plan` (resume flow), which reaches the plan's existing question.
  - Propuestas lists each pending proposal with Aprobar and Rechazar plus an optional note. The sidebar count updates.
- [ ] **Step 1: Write the failing tests:**
  - `SkillForm.test.tsx`: a missing name shows the server's 400 detail inline.
  - `ProposalsView.test.tsx`: Aprobar posts `{file, decision:"approve"}` and removes the row.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test`, `npm run build` and `uv run pytest -q`. Expected: pass.
- [ ] **Step 5: Commit** `web: skills, plans and proposals`.

### Task 9: Ajustes

**Files:**
- Create: `kibo/app/web/src/{SettingsView.tsx,settings.css}` and tests

**Interfaces:**
- Consumes: T1's routes, `theme.ts`, `/chats-usage`, `DELETE /chats/{id}`.
- Produces one page with:
  - Apariencia: segmented Automático/Claro/Oscuro, applied live.
  - Buscar en internet cuando haga falta: a switch, with the spec's explanation under it.
  - Leer en voz alta and Mostrar cómo decido: switches.
  - Versión de Kibo:
    - It shows `installed`.
    - «Buscar actualizaciones» shows either «Tienes la última versión.», or «Hay una versión nueva: 0.3.0» with «Instalar», or the error.
    - Instalar asks for confirmation («Se instalará Kibo 0.3.0. Al terminar, reinicia Kibo.»), then shows the result message.
    - In dev mode it shows «Copia de desarrollo: se actualiza con git.» and no button.
  - Chats: the size, and «Borrar todos», which asks for confirmation and then deletes the current mode's chats one by one.
- [ ] **Step 1: Write the failing tests** in `SettingsView.test.tsx`: Claro sets `data-theme="light"` and persists; «Buscar actualizaciones» with `newer` shows Instalar, and its confirm posts `/update`; dev hides the button.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm test` and `npm run build`. Expected: pass.
- [ ] **Step 5: Commit** `web: settings with appearance, web search, voice, version and storage`.

### Task 10: end-to-end in a real browser, docs and live checks

**Files:**
- Modify: `README.md` (App section), `kibo/app/web/dist/` (final build)

- [ ] **Step 1: Run** `uv run kibo serve` and open its URL in a browser. In both schemes, do one chat turn («hola»), one photo turn, one Core session on `tests/sample.py`'s folder with a diff applied and undone, approve and reject a test proposal in a temp vault copy, and open Ajustes and press «Buscar actualizaciones». Expected: every flow works, with screenshots of the dark and the light scheme.
- [ ] **Step 2: Run** `uv run python tests/live_smoke.py`, `tests/live_edits.py` and `tests/live_vision.py`. Expected: 16/16, 8/8, ALL PASS.
- [ ] **Step 3: README.** Change the App section: what the interface has, how to open it today (`kibo serve`, then open the URL; the native window comes in phase 4), and the dev loop (`npm run dev` with `KIBO_API`).
- [ ] **Step 4: Commit** `README: the app's interface; final web build`.
