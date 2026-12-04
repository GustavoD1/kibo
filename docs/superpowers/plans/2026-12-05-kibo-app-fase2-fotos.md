# Kibo app, fase 2: fotos con el modelo local — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat turn with an attached photo is answered on this Mac by the same Qwen3.5 model, loaded with `mlx_vlm.server`.

**Architecture:** `server.ensure` gets a `vision` flag that starts `mlx_vlm.server` on the same port instead of `mlx_lm.server`, so only one model is ever loaded. The new `kibo/vision.py` picks the Qwen3.5 that fits in free RAM, shrinks each image with macOS `sips`, and answers one turn through the existing PydanticAI agent (no tools) with the image as `BinaryContent`. The app's `Runner` sends turns that have images, and follow-ups about the last image, to `vision.answer`. Every other turn still goes through `run_line`.

**Tech Stack:** Python 3.13, mlx-vlm 0.8.2 (already installed), pydantic-ai `BinaryContent`, macOS `sips`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` §8 (Fotos) and §11 step 2.

## Global Constraints

- The same Qwen3.5 model already configured handles images. Nothing new is downloaded, and Gemma 4 (`foco`) is never used for images.
- "Nunca hay dos modelos cargados": the vision server uses the same `HOST`/`PORT` and replaces the text server.
- The model is chosen by free RAM, as today: the largest configured Qwen3.5 profile that fits, or else the smallest one, with a note.
- Images are shrunk to at most **1024 px** on their longest side before they reach the model.
- An image turn uses no tools and proposes no file changes. It answers with the chat history plus, as text, vault notes and web results when they are needed.
- Follow-ups about the same photo keep the vision server loaded and do not reload about 6 GB.
- Photos are never sent to an external AI in v1.
- No Claude co-author trailer in commits (owner rule for the Kibo repo).
- Live tests (`tests/live_smoke.py`, `tests/live_edits.py`) must stay green, because this phase touches the engine.

## Review Focus

1. **iPhone HEIC photo.** It is converted and answered like a JPEG. Tested in T2 (`test_prepare_heic`).
2. **Huge image (e.g. 6000×4000).** It is shrunk to 1024 px on its longest side. Tested in T2 (`test_prepare_shrinks_long_side`).
3. **A `.jpg` file that is not an image.** The owner gets a clear error event and the runner is free again, with no traceback. Tested in T2 (`test_prepare_rejects_non_image`) and T4 (`test_vision_bad_image_frees_runner`).
4. **A text turn right after an image turn.** It restarts `mlx_lm.server` and does not reuse the vision server, even though both use the same model repo. Tested in T1 (`test_ensure_restarts_when_kind_differs`).
5. **Not enough RAM for the 9B with an image.** The 4B is used, with a note. Tested in T2 (`test_pick_falls_back_to_smaller`).

---

### Task 1: `server.ensure` can start the vision server

**Files:**
- Modify: `kibo/server.py` (`ensure`, state JSON)
- Test: `tests/test_server_vision.py`

**Interfaces:**
- Produces: `server.ensure(profile: Profile, timeout: float = 300, vision: bool = False) -> None`. The state JSON gains `"kind": "vision" | "text"`. `current()` is unchanged, and a missing `kind` reads as `"text"`.

- [ ] **Step 1: Write the failing tests** in `tests/test_server_vision.py`. Monkeypatch `subprocess.Popen` with a fake that records argv and returns an object with `.pid` and `.poll() -> None`. Monkeypatch `server._ready` to return `True`, and point `server.STATE`/`STATE_DIR` at `tmp_path`.
  - `test_ensure_vision_starts_mlx_vlm`: after `ensure(p, vision=True)`, the first Popen argv has `["-m", "mlx_vlm.server", "--model", p.model, "--host", HOST, "--port", str(PORT)]` in that order and does not contain `"mlx_lm"`. The state has `kind == "vision"`.
  - `test_ensure_text_unchanged`: `ensure(p)` argv still has `"mlx_lm", "server"`, and the state has `kind == "text"`.
  - `test_ensure_reuses_same_kind`: with a state `{"pid": os.getpid(), "model": p.model, "kind": "vision", …}`, `ensure(p, vision=True)` calls no Popen.
  - `test_ensure_restarts_when_kind_differs`: the same state with `ensure(p)` (text) calls `stop()` and Popen with `mlx_lm`. Monkeypatch `server.stop` to record the call.
- [ ] **Step 2: Run** `uv run pytest tests/test_server_vision.py -v`. Expected: FAIL (unexpected kwarg `vision`).
- [ ] **Step 3: Implement.** Reuse only when `cur["model"] == profile.model and cur.get("kind", "text") == kind and _ready()`. Vision argv is `[PYTHON, "-m", "mlx_vlm.server", "--model", m, "--host", HOST, "--port", PORT]`, with `--kv-bits`/`--quantized-kv-start 2048` added when `profile.kv_bits` (both flags exist in mlx-vlm 0.8.2). Do not pass `--enable-thinking`: its default is off, and the request also sends `enable_thinking: False`. Both servers keep the same log, watchdog and state fields. Error messages name the server that failed (`mlx_vlm.server` / `mlx_lm.server`).
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass (232 + 4).
- [ ] **Step 5: Commit** `server: start mlx_vlm.server for image turns on the same port`.

### Task 2: `kibo/vision.py` — model choice and image preparation

**Files:**
- Create: `kibo/vision.py`
- Test: `tests/test_vision.py`

**Interfaces:**
- Consumes: `memory.available_gb()`, `server.current()`, `config.PROFILES`, `config.SAFETY_GB`.
- Produces:
  - `VISION_EXTRA_GB: float = 1.6`. This is the image peak minus the text peak, measured on Qwen3.5-9B at 1024×768 (7.1 − 5.5). T5 checks it.
  - `MAX_SIDE = 1024`
  - `pick_profile() -> tuple[Profile, str]` returns the profile, with `est_gb` raised by `VISION_EXTRA_GB` through `dataclasses.replace`, and a note that is `""` when it fits. Candidates are the `PROFILES` whose `model` contains `"Qwen3.5"` (case-insensitive), largest `est_gb` first. With no candidate it raises `RuntimeError("No tengo configurado un modelo Qwen3.5 para entender fotos.")`.
  - `prepare(src: Path, out_dir: Path) -> Path` returns a JPEG in `out_dir` with its longest side ≤ `MAX_SIDE`. On failure it raises `ValueError(f"No pude abrir la imagen {src.name}")`.

- [ ] **Step 1: Write the failing tests.** Build fixtures with Pillow (`PIL.Image.new("RGB", (w, h), "red").save(...)`); Pillow is installed with mlx-vlm.
  - `test_pick_largest_that_fits`: PROFILES has `diario` (Qwen3.5-9B, 5.5) and `foco` (gemma, 14.5). With 20 GB free it returns the 9B profile with `est_gb == 5.5 + 1.6` and note `""`. Gemma is never returned.
  - `test_pick_falls_back_to_smaller`: profiles are 9B (5.5) and 4B (4.2), with `available_gb` at 6.0 and no current server. It returns the 4B, and the note contains "RAM libre".
  - `test_pick_counts_loaded_model`: free 3.0, with the current server's `est_gb` at 5.5, so 8.5 is usable. It returns the 9B.
  - `test_pick_no_qwen_raises`: only gemma is configured, so it raises `RuntimeError`.
  - `test_prepare_shrinks_long_side`: 3000×1500 PNG → result `.jpg` and `max(Image.open(r).size) == 1024`.
  - `test_prepare_keeps_small`: 800×600 stays 800×600 (as a JPEG).
  - `test_prepare_heic`: make a HEIC with `sips -s format heic in.png --out in.heic`. Skip if sips fails. The result is a JPEG.
  - `test_prepare_rejects_non_image`: a `.jpg` with text content raises `ValueError` and the message contains the filename.
- [ ] **Step 2: Run** `uv run pytest tests/test_vision.py -v`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `pick_profile`: usable = free + loaded `est_gb`, as in `agent.choose_profile`. Return the first candidate with `usable >= est_gb + SAFETY_GB`; otherwise return the smallest one, with the note `f"RAM libre {usable:.1f} GB: uso {label} para la foto; puede ir lento."`. `prepare`: `sips -Z 1024 -s format jpeg <src> --out <out_dir>/<stem>.jpg`, plus `-Z` only when the image is larger (read its size with `sips -g pixelWidth -g pixelHeight`). A non-zero exit or a missing output file raises the ValueError. Comment: `shortcut: sips is macOS-only, like the rest of Kibo; use Pillow + pillow-heif if Kibo runs elsewhere`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `vision: pick the Qwen3.5 that fits and shrink photos with sips`.

### Task 3: `vision.answer` — one image turn

**Files:**
- Modify: `kibo/vision.py`, `kibo/agent.py` (`Session.images`)
- Test: `tests/test_vision.py`

**Interfaces:**
- Consumes: `agent._agent(profile, "query-vault", False, tools=[])`, `agent.with_notes`, `agent.log`, `router.wants_web`, `delegate.web_enabled`, `web.context`, `lang.hint()`, `server.model_lock`, `server.ensure(..., vision=True)`, `server.touch`, `ui.thinking`, `ui.answer`, `ui.error`, `ui.info`.
- Produces:
  - `agent.Session.images: list[str] = field(default_factory=list)` holds the original attachment paths of the last image turn.
  - `vision.answer(text: str, images: list[Path], session: agent.Session) -> str | None`. It returns the answer, or `None` after `ui.error`.

- [ ] **Step 1: Write the failing tests.** Monkeypatch `agent._agent` to return a fake with `run_sync(prompt, message_history=None)` that records its arguments and returns an object whose `.output` is `"Es un cuadrado rojo."`. Also stub `server.ensure`, `server.touch` and `pick_profile`, and use the `rec_sink` fixture.
  - `test_answer_sends_images`: two PNGs → the recorded prompt is a list `[str, BinaryContent, BinaryContent]`, each with `media_type == "image/jpeg"`. `server.ensure` was called with `vision=True`. The return value is `"Es un cuadrado rojo."`. `rec_sink` recorded one `answer`, and `session.images` equals the given paths as `str`. `session.turns[-1][0] == text`.
  - `test_answer_adds_notes_unless_follow_up`: monkeypatch `agent.with_notes` to append `"NOTAS"`. A first turn's text part contains `"NOTAS"`. For a follow-up (`session.turns` non-empty, text `"¿y el fondo?"`), it does not.
  - `test_answer_web_block`: `router.wants_web` returns `"actual"`, and `web.context` returns an object with `.block="WEB"` and `.urls=["u"]`. The text part contains `"WEB"` and the answer event has `urls == ["u"]`.
  - `test_answer_error`: `run_sync` raises → `ui.error` is recorded, the return is `None`, and `server.touch` ends with `busy=False`.
- [ ] **Step 2: Run** `uv run pytest tests/test_vision.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Order: `pick_profile()` (its note goes to `ui.info`), then the web context (only if `delegate.web_enabled()` and `router.wants_web(text)`, inside `ui.thinking("Buscando en internet…")`), then `with server.model_lock(), ui.thinking("Cargando … para ver la foto…" if not already loaded as vision else "Mirando la foto…")`, `ensure(profile, vision=True)`, `touch(busy=True)`. Images go to `prepare` in a `tempfile.TemporaryDirectory()`, then `BinaryContent(data=bytes, media_type="image/jpeg")`. The prompt text is `with_notes(text)` unless `session.follow_up(text)`, plus the web block, plus `lang.hint()`, sent with `message_history=session.messages() or None`. `touch(busy=False)` goes in `finally`. On success: `ui.answer(out, profile.name, seconds, trace=["foto · sin herramientas", *notes], urls=…, extra="🖼️ foto")`, `session.remember(text, out)`, `session.images = [str(p) for p in images]`, and `agent.log(text, f"Answered about {len(images)} image(s) locally ({profile.name})", ["vision"])`. Not recorded in `trajectory` (the finetune dataset is text-only). Comment that line with `shortcut: image turns stay out of the finetune dataset; add them when finetune learns images`. On an exception: `ui.error(f"No he podido mirar la foto: {first line}")` and return `None`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `vision: answer a turn about a photo with notes, web and chat history`.

### Task 4: the Runner sends image turns to `vision.answer`

**Files:**
- Modify: `kibo/app/runner.py` (`_attachments`, `_turn`)
- Test: `tests/test_app_runner.py`

**Interfaces:**
- Consumes: `vision.answer(text, images, session)`, `agent.Session.images`, `agent.Session.follow_up`.
- Produces: `Runner._attachments(chat_id, files) -> tuple[str, list[Path]]` returns (document text, validated image paths). The `Las fotos llegan en la próxima versión` warning is removed.

- [ ] **Step 1: Write the failing tests** (update `test_attachments`, then add):
  - `test_attachments`: no longer expects the "fotos" warn. `a.txt` still reaches `run_line`.
  - `test_image_turn_goes_to_vision`: create `f.jpg` in the chat's files dir and monkeypatch `vision.answer` to record `(text, images)` and return `"ok"`. Submitting `"¿qué es?"` with `["f.jpg", "a.txt"]` calls vision once, with `images == [<files dir>/f.jpg]`, and the text contains `[Adjunto: a.txt]`. `run_line` is not called, and the Kibo message saved in the chat has text `"ok"`.
  - `test_follow_up_reuses_last_image`: after that turn, submitting `"¿y el fondo?"` with no files calls vision again with the same image.
  - `test_new_topic_leaves_vision`: after an image turn, `"cuéntame sobre mis proyectos de este mes"` (no follow-up words, more than 4 words) goes to `run_line`, and `session.images == []` afterwards.
  - `test_command_never_goes_to_vision`: after an image turn, `"/estado"` goes to `run_line`.
  - `test_vision_bad_image_frees_runner`: the real `vision.answer` with `prepare` raising ValueError → an `error` event, then `done`. A second `submit` is accepted (no `Busy`).
- [ ] **Step 2: Run** `uv run pytest tests/test_app_runner.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** In `_turn`, after `_session(chat)`: `docs, images = self._attachments(...)`. If `images`, or if `session.images and not text.startswith("/") and session.follow_up(text)`, then call `vision.answer(text + docs, images or [Path(p) for p in session.images], session)` and keep `(session, folder)` cached. Otherwise set `session.images = []` and call `run_line` as today. The chat's message saving and `chat.turns` stay where they are, since `session.remember` already updated the turns. Image types stay those in `IMAGE_TYPES`, and the same path checks apply to images and documents.
- [ ] **Step 4: Run** `uv run pytest -q` and `uv run ruff check .`. Expected: all pass, lint clean.
- [ ] **Step 5: Commit** `app: photo turns and their follow-ups go to the local vision model`.

### Task 5: live check, 16 GB measurement and docs

**Files:**
- Create: `tests/live_vision.py` (not collected by pytest, like `live_smoke.py`)
- Modify: `kibo/vision.py` (`VISION_EXTRA_GB` if the measurement differs by more than 0.3 GB), `README.md` (App section: photos line)

- [ ] **Step 1: Write `tests/live_vision.py`.** For each Qwen3.5 repo in `[configured diario, "mlx-community/Qwen3.5-4B-4bit" if its weights are already in the HF cache]`, it builds a 1600×1200 PNG (red square on a white background), forces that profile, and runs `vision.answer("¿De qué color es el cuadrado? Una palabra.", [png], Session())`. It samples the server pid's RSS every 0.2 s (`ps -o rss= -p PID`) and prints `model, seconds, peak_gb, answer`. It asserts `"rojo" in answer.lower()`. Then it runs one text turn through `run_line("hola", …)` and asserts that `server.current()["kind"] == "text"`. It exits non-zero on any failure.
- [ ] **Step 2: Run** `uv run python tests/live_vision.py`. Expected: PASS lines for each model, with peak_gb printed. If the 4B weights are not cached, print `4B: not downloaded, skipped` and do not download them. The 9B peak must be within 0.3 GB of 7.1. Otherwise set `VISION_EXTRA_GB = peak − text est_gb` and note the measured values in a comment.
- [ ] **Step 3: Run** `uv run python tests/live_smoke.py` and `uv run python tests/live_edits.py`. Expected: 16/16 and 8/8.
- [ ] **Step 4: README.** Add one line in the App section: photos are understood locally by Qwen3.5 through `mlx-vlm`, shrunk to 1024 px, and never sent out.
- [ ] **Step 5: Commit** `Live vision check, measured image peak, README photos line`.
