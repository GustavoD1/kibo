# Kibo app · Fase 1: backend — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `kibo serve` expone el motor de Kibo Core a una interfaz (eventos por WebSocket y una API REST) con chats
guardados, sin cambiar en nada la terminal.

**Architecture:** `ui.py` gana un *sink* intercambiable: sin sink, todo se pinta en la terminal como hoy; con el sink
de la app, cada llamada se convierte en un evento. El bucle de comandos de la terminal se extrae a `run_line`, que la
terminal y la app usan por igual. `kibo/app/` (runner de turnos, chats, API FastAPI) se apoya solo en eso.

**Tech Stack:** Python 3.13, FastAPI + uvicorn + websockets (ya en `uv.lock`), pytest + FastAPI `TestClient`.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` (secciones 5, 6, 7, 9 «modo desarrollo» y 10).

**Fases siguientes, cada una con su plan, su rama y su PR:**
2. fotos con `mlx-vlm`;
3. interfaz, con `frontend-design` y `/ui-ux`;
4. cascarón Tauri y `kibo app`;
5. `.dmg` e instalador;
6. skill «guardar chat en memoria».

Cada plan se escribe al empezar su fase.

## Global Constraints

- Rama `feat/app-backend` desde `main`. Un solo PR al terminar la fase. Merge commit con la CI en verde y después se borra la rama. Sin trailer de Claude.
- Sin dependencias nuevas fuera de `uv.lock`. `fastapi`, `uvicorn` y `websockets` se declaran explícitas en `pyproject.toml`, con versión mínima la del lock: `fastapi>=0.165`, `uvicorn>=0.55`, `websockets>=17.4`.
- La terminal no cambia de aspecto ni de comportamiento. `live_smoke.py` y `live_edits.py` en verde al final, con `kibo` cerrado.
- El backend escucha solo en `127.0.0.1`. Toda la API y el WebSocket exigen el token; la página estática no.
- Un turno a la vez en el backend; entre procesos, un único usuario del modelo a la vez (`server.model_lock`).
- Chats en `VAULT/.kibo/chats/<modo>/<id>.json` y adjuntos en `VAULT/.kibo/chats/files/<id>/`. El modo es `chat` o `core`.
- Los textos para el usuario, en español, como los de la terminal.
- `ruff check` (config del repo) y `uv run pytest` en verde en cada commit.

## Review Focus

1. **Carpeta no válida en Core** (la carpeta personal, `/`, `privado/` o una que no existe): `core.open_folder` hace `SystemExit`. La API debe responder 400 con el mensaje, sin tumbar el servidor. Lo prueba la Tarea 9.
2. **Mensaje enviado mientras hay un turno en curso:** debe responder 409 «Kibo está ocupado con otra respuesta», sin quedarse en cola en silencio. Lo prueba la Tarea 8.
3. **Parar mientras Kibo espera un «sí»:** la pregunta se cancela, el turno termina con `done` y `stopped: true`, y el siguiente turno funciona. Lo prueba la Tarea 8.
4. **Nombre de adjunto con ruta** (`../../x`, `/etc/passwd`): se guarda solo con el nombre base saneado, dentro de la carpeta del chat. Lo prueba la Tarea 6.
5. **JSON de un chat corrupto:** la lista lo salta y lo avisa, y el resto de chats aparece. Lo prueba la Tarea 6.

---

### Task 1: El sink de `ui.py`

**Files:**
- Modify: `kibo/ui.py` (funciones `answer`, `info`, `warn`, `error`, `ok`, `step`, `thinking`, `ask`; nuevas `set_sink`, `panel`, `say`, `clear`, `interactive`, `check_cancel`)
- Modify: los 14 usos directos de `ui.console` en `kibo/__main__.py` (líneas 85, 131, 135, 158, 230, 296, 312, 403, 625, 774, 779, 791, 819) y `kibo/edits.py:752`
- Modify: `kibo/edits.py:745` (`sys.stdin.isatty()` pasa a `ui.interactive()`)
- Test: `tests/test_ui_sink.py`

**Interfaces:**
- Produces:
  - `ui.set_sink(sink: object | None) -> None`;
  - `ui.panel(body: str, title: str = "", kind: str = "text") -> None`, con `kind` en `"text" | "dim" | "diff"`;
  - `ui.say(text: str) -> None`;
  - `ui.clear() -> None`;
  - `ui.interactive() -> bool`;
  - `ui.check_cancel() -> None`.
- El sink implementa los mismos nombres que delega `ui`: `answer(**kw)`, `info(msg)`, `warn(msg)`, `error(msg)`, `ok(msg)`, `step(i, n, text)`, `thinking(msg)` (gestor de contexto), `ask(question, default, options)`, `panel(body, title, kind)`, `say(text)`, `clear()`, `check_cancel()`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_without_sink_terminal_prints(capsys_console):  # fixture: ui.console = Console(file=StringIO(), width=100)
    ui.set_sink(None); ui.info("hola")
    assert "hola" in capsys_console.getvalue()

def test_sink_receives_calls_and_terminal_stays_silent(capsys_console):
    rec = RecordingSink(); ui.set_sink(rec)
    ui.info("a"); ui.warn("b"); ui.panel("-x\n+y", "f.py", "diff"); ui.say("c")
    with ui.thinking("Pensando…"): pass
    ui.answer("texto", "diario", 1.5, urls=["https://e.com"])
    assert [e[0] for e in rec.calls] == ["info", "warn", "panel", "say", "thinking", "answer"]
    assert capsys_console.getvalue() == ""

def test_interactive_true_with_sink():
    ui.set_sink(RecordingSink()); assert ui.interactive() is True

def test_review_asks_the_sink_and_applies(django):  # fixture existente: sesión en la carpeta de ejemplo
    # una Staging con un cambio; el sink responde «s» → el archivo queda escrito
```

`RecordingSink` (en el test) guarda `(nombre, args)` y devuelve `"s"` en `ask`. La fixture `capsys_console` va en `tests/conftest.py` y restaura `ui.console` y `set_sink(None)` al terminar.

- [ ] **Step 2: `uv run pytest tests/test_ui_sink.py -q`** → FAIL (`set_sink` no existe)
- [ ] **Step 3: Implementar.**
  - Una variable de módulo `_sink = None`. Cada función pública empieza con `if _sink: return _sink.<nombre>(...)`. El cuerpo de la terminal no se toca.
  - `answer` le pasa al sink todos sus argumentos por nombre.
  - `panel` en la terminal hace `console.print(Panel(...))`: con `Syntax(..., "diff", theme="ansi_dark")` si `kind == "diff"` y con `Text(style="dim")` si es `"dim"`.
  - `say` hace `console.print(text)` y `clear` hace `console.clear()`.
  - `interactive()` devuelve `_sink is not None or sys.stdin.isatty()`.
  - `check_cancel()` no hace nada sin sink.
  - `thinking()` llama a `check_cancel()` al entrar y al salir.
  - Sustituir los 14 `ui.console.print/clear` por `ui.panel`, `ui.say` o `ui.clear`, con el mismo texto y el mismo estilo.
- [ ] **Step 4: `uv run pytest -q`** → todo PASS, incluidos los 165 actuales
- [ ] **Step 5: Commit** `git commit -m "ui: swappable sink, so another front end can receive what the terminal prints"`

### Task 2: Opciones estructuradas en `ui.ask`

**Files:**
- Modify: `kibo/ui.py` (`ask(question: str, default: str = "", options: list[tuple[str, str]] | None = None) -> str`)
- Modify: los 13 sitios de `ui.ask` (`kibo/edits.py:758`; `kibo/__main__.py:61, 82, 107, 140, 146, 177, 181, 231, 235, 243, 308, 329`)
- Test: `tests/test_ui_sink.py`

**Interfaces:**
- Produces: `options` es una lista de pares `(tecla, etiqueta)`, por ejemplo `[("s", "Sí"), ("n", "No"), ("t", "Sí a todos")]`. `None` significa respuesta de texto libre («¿Qué cambio?», «¿Cuál retomo?»). La terminal ignora `options` y sigue mostrando la misma pregunta.

- [ ] **Step 1: Test que falla**

```python
def test_every_ask_with_letters_passes_options():
    import ast, pathlib
    for f in ["kibo/edits.py", "kibo/__main__.py"]:
        for node in ast.walk(ast.parse(pathlib.Path(f).read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "ask":
                src = ast.unparse(node)
                if " = " in src:   # «s = sí · n = no»: preguntas de letras
                    assert "options=" in src, src
```

- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Añadir `options=[...]` en cada sitio de letras**, con las mismas letras que su texto. En `edits.py:758` la opción `t` solo aparece cuando hay más de un cambio.
- [ ] **Step 4: `uv run pytest -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "ui.ask: structured options next to the lettered question"`

### Task 3: `run_line`, el bucle de comandos compartido

**Files:**
- Modify: `kibo/__main__.py` (se extrae el cuerpo del `try` de `chat()`, líneas 755-813, a una función)
- Test: `tests/test_run_line.py`

**Interfaces:**
- Produces: `run_line(text: str, session: agent.Session, folder, confirm=None) -> agent.Session`.
  - Ejecuta un comando `/…` o un turno y devuelve la sesión: la misma, o una nueva tras `/nuevo`.
  - `/salir`, `/ayuda`, `/limpiar` y `/modelo` sin argumento siguen siendo cosa de `chat()`, porque son de la terminal.
  - `/voz` usa `confirm`, y sin `confirm` envía directamente lo transcrito.
- Produces: `COMMANDS_APP: dict[str, str]`: los comandos que tienen sentido en la app, con su descripción, para el menú `/`. Son `ui.COMMANDS` menos `/salir`, `/ayuda` y `/limpiar`, más `core.COMMANDS` cuando hay carpeta.

- [ ] **Step 1: Tests que fallan**

```python
def test_nuevo_returns_fresh_session(): s = agent.Session(); s.turns=[("a","b")]; assert run_line("/nuevo", s, None).turns == []
def test_unknown_command_warns(rec_sink): run_line("/xyz", agent.Session(), None); assert ("warn",) == rec_sink.calls[-1][:1]
def test_text_goes_to_handle(monkeypatch): # monkeypatch handle → registra; run_line("hola", ...) la llama con mode de mention()
def test_deshacer_without_folder_is_unknown(rec_sink): run_line("/deshacer", agent.Session(), None); assert rec_sink.calls[-1][0] == "warn"
```

(`rec_sink` es una fixture en `conftest.py` que pone un `RecordingSink` y lo quita al terminar.)

- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar `run_line` moviendo el código**, sin reescribirlo. `chat()` queda como `session = run_line(text, session, folder, confirm)` dentro del mismo `try/except KeyboardInterrupt`.
- [ ] **Step 4: `uv run pytest -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "Extract run_line from the chat loop so the app reuses every command"`

### Task 4: Lanzar una skill con `/nombre`

**Files:**
- Modify: `kibo/router.py` (`route(request: str, force_skill: str | None = None) -> Route`)
- Modify: `kibo/__main__.py` (`handle`, `handle_one` y `run_line` pasan el `force_skill`)
- Modify: `kibo/skills.py` (nueva `slash_names() -> dict[str, str]`: nombre → título de las skills instaladas, las del núcleo incluidas)
- Test: `tests/test_regressions.py`

**Interfaces:**
- Produces:
  - en `run_line`, si `cmd[1:]` está en `skills.slash_names()`, el resto de la línea se trata como petición con esa skill forzada;
  - `route(..., force_skill=X).skill == X`, con `"skill /X elegida por ti"` en `reasons`;
  - `COMMANDS_APP` (de la Tarea 3) se completa con las skills de `slash_names()`.

- [ ] **Step 1: Tests que fallan**

```python
def test_route_force_skill(): r = route("lo que sea", force_skill="daily-close"); assert r.skill == "daily-close"
def test_slash_skill_forces_it(monkeypatch): # handle_one registra r.skill; run_line("/daily-close hoy", ...) → "daily-close"
def test_slash_names_has_core_skills(): assert "query-vault" in skills.slash_names()
```

- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar.** Con `force_skill`, `route` no busca por palabras y salta directamente al cálculo del peso y de la web.
- [ ] **Step 4: `uv run pytest -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "Run a skill by name with /skill-name"`

### Task 5: Un solo usuario del modelo entre procesos

**Files:**
- Modify: `kibo/server.py` (`model_lock()`, `stop(only_mine: bool = False)`; `server.json` guarda `owner` y `watchdog`)
- Modify: `kibo/__main__.py` (`run_line` envuelve los turnos y `/plan` en `server.model_lock()`)
- Test: `tests/test_server_lock.py`

**Interfaces:**
- Produces:
  - `server.model_lock()`: gestor de contexto con `fcntl.flock` sobre `STATE_DIR / "model.lock"`. Si está ocupado, `ui.info("Otro Kibo está usando el modelo; espero a que termine…")` y espera bloqueado.
  - `server.stop(only_mine=True)` solo para el servidor si `cur["owner"] == os.getpid()`.
  - `server.current()` añade `owner` (el pid que lo arrancó) y `watchdog` (el pid del vigilante).

- [ ] **Step 1: Tests que fallan**

```python
def test_second_lock_waits_and_says_so(rec_sink, tmp_path):
    # un proceso hijo (multiprocessing) toma el lock y lo suelta a los 0,5 s; el test lo toma → tarda ≥0,4 s y
    # rec_sink.calls contiene ("info", ...«Otro Kibo»...)
def test_stop_only_mine_leaves_foreign_server(monkeypatch):
    # STATE con owner=os.getpid()+1 y pid vivo (monkeypatch _alive → True, os.kill registra) → stop(only_mine=True) no mata nada
```

- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar.** `ensure` escribe `owner: os.getpid()` y el pid del vigilante.
- [ ] **Step 4: `uv run pytest -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "Model lock across processes: the app and the terminal can run together"`

### Task 6: Chats guardados

**Files:**
- Create: `kibo/app/__init__.py`, `kibo/app/chats.py`
- Test: `tests/test_app_chats.py`

**Interfaces:**
- Produces (`kibo/app/chats.py`):
  - `@dataclass Chat`: `id: str`, `mode: str`, `title: str`, `created: float`, `updated: float`, `folder: str | None`, `messages: list[dict]`, `turns: list[list[str]]`. Cada mensaje es `{"role": "user" | "kibo", "text", "files": [...], "meta": {...}}`.
  - `new(mode: str, folder: str | None = None) -> Chat`: el `id` es `uuid4().hex[:12]` y el título, «Nuevo chat».
  - `save(chat: Chat) -> None`: el título pasa a ser los primeros 60 caracteres del primer mensaje del usuario.
  - `load(chat_id: str) -> Chat`: busca en los dos modos y lanza `KeyError` si no existe.
  - `list_chats(mode: str) -> list[dict]`: `{id, title, updated, folder}`, del más nuevo al más viejo. Salta los JSON corruptos con un aviso en el log.
  - `delete(chat_id: str) -> None`: borra el JSON y su carpeta de adjuntos.
  - `usage_bytes() -> int`.
  - `add_file(chat_id: str, name: str, data: bytes) -> str`: devuelve el nombre guardado.
  - `notice_due() -> bool` y `mark_notice_seen() -> None`, con la marca en `VAULT/.kibo/chats/.notice-seen`.

- [ ] **Step 1: Tests que fallan**: ida y vuelta de `save`/`load`; `list_chats` ordenado y filtrado por modo; un JSON corrupto se salta (Review Focus 5); `delete` borra también los adjuntos; `add_file("x", "../../etc/passwd", b"1") == "passwd"` y queda dentro de `files/x/` (Review Focus 4); `notice_due()` es True y, tras `mark_notice_seen()`, False; `usage_bytes()` crece al añadir un archivo.
- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar.** Se escribe de forma atómica: primero un `.tmp` y luego `os.replace`.
- [ ] **Step 4: `uv run pytest tests/test_app_chats.py -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "app: chats saved locally in the vault"`

### Task 7: `AppSink`, de llamadas a eventos

**Files:**
- Create: `kibo/app/sink.py`
- Test: `tests/test_app_sink.py`

**Interfaces:**
- Consumes: el protocolo del sink de la Tarea 1.
- Produces: `class AppSink(emit: Callable[[dict], None])`.
  - Cada evento es un `dict` con `type` y `turn`. Los `type` son `thinking`, `thinking_end`, `info`, `warn`, `error`, `ok`, `step`, `panel`, `say`, `answer` y `question`.
  - `answer` lleva `text`, `model`, `model_label`, `seconds`, `sources`, `urls`, `warnings`, `trace` y `changes`. Usa la misma limpieza que la terminal (`ui.clean`, `ui.web_refs`, `ui.drop_disclaimer`) y actualiza `ui.last`.
  - `question` lleva `id`, `text`, `options` (una lista de `{key, label}` o `null`) y `default`. `ask` bloquea hasta `answer_question(qid, value)` o `cancel()`.
  - `begin(turn_id: str)`, `cancel()` y `answer_question(qid: str, value: str) -> bool`.
  - `check_cancel()` lanza `KeyboardInterrupt` si el turno está cancelado. `ask` cancelado también lanza `KeyboardInterrupt`.

- [ ] **Step 1: Tests que fallan**:
  - `ask` en un hilo: el test lee el evento `question` y lo responde con `answer_question(qid, "s")`; el hilo recibe `"s"`.
  - `cancel()` durante `ask` hace que el hilo reciba `KeyboardInterrupt`.
  - `answer(...)` emite un evento con `sources` limpios y `model_label == ui.MODEL_LABEL["diario"]`.
- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar** con `threading.Event` por pregunta.
- [ ] **Step 4: Ejecutar** → PASS
- [ ] **Step 5: Commit** `git commit -m "app: sink that turns the engine's output into events"`

### Task 8: El runner de turnos

**Files:**
- Create: `kibo/app/runner.py`
- Test: `tests/test_app_runner.py`

**Interfaces:**
- Consumes: `run_line` (Tarea 3), `AppSink` (Tarea 7), `chats` (Tarea 6), `server.model_lock` (Tarea 5).
- Produces: `class Runner(emit: Callable[[dict], None])`.
  - `submit(chat_id: str, text: str, files: list[str]) -> str`: devuelve `turn_id` y lanza `Busy` si hay un turno en curso.
  - `stop() -> None`.
  - `answer(qid: str, value: str) -> bool`.
  - `voice(chat_id: str) -> str`: graba con `voice.record` hasta el silencio, transcribe y devuelve el `turn_id`; el texto llega en un evento `voice_text` para confirmarlo en el cuadro de texto.
  - `settings(model: str | None, speak: bool | None, details: bool | None) -> dict`.
- Comportamiento:
  - Un hilo por turno; nunca dos a la vez.
  - Cada chat tiene una `agent.Session`, en caché por `chat_id`, que se recupera de `chat.turns`. En Core, con `core.Folder(open_folder(chat.folder), ws.overview())`.
  - Los adjuntos de documentos se añaden al texto del turno como contexto, con los lectores que ya tiene el motor para cada formato. Las imágenes son de la fase 2: ahora se rechazan con `warn` («Las fotos llegan en la próxima versión»).
  - Al terminar: el mensaje de Kibo se guarda en el chat con `meta` = el último evento `answer`; se guarda `chat.turns` y se emite `done` con `{turn, stopped}`. Si `speak` está activo, se llama a `voice.speak`.
  - `stop()`:
    1. `sink.cancel()`;
    2. `ctypes.pythonapi.PyThreadState_SetAsyncExc(thread_id, KeyboardInterrupt)`;
    3. `pkill -P <pid>` de los hijos, salvo `server.current()["pid"]` y `["watchdog"]`;
    4. `voice` en curso → `_stop_voice()`.

    `shortcut: la generación ya pedida al servidor del modelo sigue hasta acabar (no hay cancelación en mlx_lm.server); el siguiente turno espera al lock. Mejorar con streaming y cierre de la conexión si molesta.`

- [ ] **Step 1: Tests que fallan** (con `run_line` sustituido por funciones falsas):
  - un turno emite `done` y deja el mensaje guardado;
  - un segundo `submit` durante un turno lanza `Busy` (Review Focus 2);
  - `stop()` durante un `ask` termina con `done(stopped=True)` y el siguiente `submit` funciona (Review Focus 3);
  - un adjunto `.txt` llega dentro del texto que recibe `run_line`;
  - un adjunto `.jpg` emite un `warn`.
- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar**
- [ ] **Step 4: `uv run pytest -q`** → PASS
- [ ] **Step 5: Commit** `git commit -m "app: turn runner (one at a time, stop, voice, chat memory)"`

### Task 9: API y `kibo serve`

**Files:**
- Create: `kibo/app/api.py`, `kibo/app/library.py`, `kibo/app/web/index.html` (página provisional: «La interfaz llega en la fase 3»)
- Modify: `kibo/cli.py` (subcomando `serve`), `pyproject.toml` (dependencias explícitas)
- Test: `tests/test_app_api.py`

**Interfaces:**
- Consumes: `Runner`, `chats`, `skills.validate/install/dynamic/slash_names`, `plans.pending/load/summary`, `COMMANDS_APP`.
- Produces (`kibo/app/library.py`):
  - `list_skills() -> dict`: `{"proposed": [...], "mine": [...], "core": [...]}`, cada una con `{name, title, summary, keywords}`;
  - `add_skill(draft: dict) -> str`: con `skills.SkillDraft(**draft)`, `validate` (los errores dan `ValueError`) e `install(d, "app: añadida a mano", "app")`;
  - `list_plans() -> list[dict]`;
  - `list_proposals() -> list[dict]`: las de `propuestas/*.md` con `status: pending`, con `{file, title, kind, created}`;
  - `decide(file: str, decision: str, note: str) -> None`:
    - con `approve`, pone `status: approved` y `approved: <hoy>` y añade `## Decision` con `note` y «(desde la app)»;
    - con `reject`, pone `status: rejected`;
    - rechaza rutas fuera de `propuestas/`.
- Produces (`kibo/app/api.py`): `create_app(token: str, runner: Runner | None = None) -> FastAPI`. Todas las rutas `/api/*` exigen `Authorization: Bearer <token>` o `?t=<token>`; si no, 401 (en el WebSocket, cierre con 4401). `/` sirve `kibo/app/web/dist/index.html` si existe y, si no, `web/index.html`.

| Método | Ruta | Cuerpo / respuesta |
|---|---|---|
| GET | `/api/status` | `{version, free_gb, loaded, npu, dev}`: `dev` es true si `uv tool` tiene `kibo` editable |
| GET | `/api/commands?folder=0\|1` | `[{name, desc, kind}]`, con `kind` `command` o `skill` |
| GET/POST | `/api/chats?mode=` · `/api/chats` `{mode, folder?}` | lista · chat nuevo. Una carpeta no válida da 400 con el mensaje de `open_folder` (Review Focus 1) |
| GET/DELETE | `/api/chats/{id}` | chat · 204 |
| GET | `/api/chats-usage` | `{bytes, notice_due}` · POST `/api/chats-notice-seen` |
| PUT | `/api/chats/{id}/files/{name}` | cuerpo en crudo → `{name}` |
| POST | `/api/chats/{id}/messages` | `{text, files}` → `{turn}`; 409 si `Busy` |
| POST | `/api/stop` · `/api/answer` `{id, value}` · `/api/voice` `{chat}` · `/api/settings` | — |
| POST | `/api/chats/{id}/feedback` | `{sentiment, text}` → `feedback()` como `/mal` y `/bien` |
| GET/POST | `/api/skills` · `/api/plans` · `/api/proposals` · `/api/proposals/decide` `{file, decision, note}` | `library` |
| WS | `/api/events?t=` | cada evento del runner como JSON |

- `kibo serve [--port N]`:
  - `N=0` es un puerto libre y es el valor por defecto;
  - genera el token con `secrets.token_urlsafe(32)` e imprime **una línea JSON** en stdout: `{"port", "token", "version", "pid"}`;
  - arranca uvicorn en `127.0.0.1`;
  - al recibir `SIGTERM`/`SIGINT`, hace `server.stop(only_mine=True)`.

- [ ] **Step 1: Tests que fallan** (con `TestClient`):
  - sin token da 401, también en el WebSocket;
  - con token, `/api/status` da 200;
  - `POST /api/chats {"mode": "core", "folder": str(Path.home())}` da 400 con «carpeta personal» (Review Focus 1);
  - `messages` con el runner ocupado da 409;
  - `decide` con `../AGENTS.md` da 400;
  - `add_skill` con un borrador válido crea `sistema/skills/<name>.md` en el vault de pruebas;
  - `/api/commands` incluye `/plan` y `/query-vault`.
- [ ] **Step 2: Ejecutar** → FAIL
- [ ] **Step 3: Implementar.** El runner emite hacia todas las conexiones WebSocket abiertas con `anyio.from_thread`, o con una cola que lee cada conexión.
- [ ] **Step 4: `uv run pytest -q` y `uvx ruff@0.17.6 check .`** → PASS
- [ ] **Step 5: Prueba a mano:** `kibo serve`, y luego `curl -H "Authorization: Bearer $T" 127.0.0.1:$P/api/status` → JSON con `version: "0.2.0"`
- [ ] **Step 6: Commit** `git commit -m "app: kibo serve with the REST API and the event WebSocket"`

### Task 10: Cierre de la fase

- [ ] **Step 1:** Con `kibo` cerrado: `uv run python tests/live_smoke.py` (16/16) y `uv run python tests/live_edits.py` (8/8). La terminal se comporta igual que antes.
- [ ] **Step 2:** Prueba de extremo a extremo a mano, con `kibo serve` y un script `websockets` en el scratchpad:
  1. crear un chat;
  2. enviar «hola»;
  3. recibir `thinking`, `answer` y `done`;
  4. reabrir el chat: los `turns` se conservan.
- [ ] **Step 3:** Añadir una sección «App (en desarrollo)» al README con `kibo serve` y un enlace al diseño. Commit.
- [ ] **Step 4:** Push y PR «App backend: kibo serve» con un resumen de lo hecho. Esperar a la CI, hacer el merge commit y borrar la rama.
