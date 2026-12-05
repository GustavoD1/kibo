# Kibo app, fase 4: cascarón Tauri y `kibo app` — Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans), as phases 2–3: cheaper than one subagent per task. Final review at the end.

**Goal:** `Kibo.app` opens the interface in its own window with a Dock icon, a global shortcut and the B icon; it starts `kibo serve` and stops it on quit. `kibo app` opens it from the terminal.

**Architecture:** A thin Tauri 2 shell in `app/` (Rust, no UI and no Kibo logic). On launch it finds the `kibo` binary (a Finder-launched app has no shell PATH), spawns `kibo serve`, reads its one JSON line (`port`, `token`) and opens a window on `http://127.0.0.1:<port>/?t=<token>`. On quit it sends SIGTERM, so the backend's lifespan stops the runner and frees the model it started (already in `kibo/app/api.py`). The web interface gets a native folder picker through `window.__TAURI__.dialog` when it runs inside the shell, and keeps the typed path otherwise.

**Tech Stack:** Rust 1.100 (Homebrew rustup), Tauri 2, tauri-plugin-dialog, tauri-plugin-global-shortcut, libc (SIGTERM), `@tauri-apps/cli` 2 via npm in `app/`; React (existing web), pytest, vitest, cargo test.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` §5 (Cascarón), §9 (`kibo app`), §10 (micrófono), §11 step 4.

## Global Constraints

- The shell holds no interface and no Kibo logic; everything else stays in the `kibo` package.
- The backend listens on 127.0.0.1 with its token; the shell only opens that URL. Links to other hosts open in the default browser, never inside the window.
- Quitting the app (Cmd+Q or closing the window) sends SIGTERM to the `kibo serve` it started, never SIGKILL first, so chats are saved and only the model server the app started is stopped.
- `NSMicrophoneUsageDescription` is declared so macOS asks for the mic in Kibo's name.
- `app/src-tauri/tauri.conf.json` version equals `pyproject.toml` (a pytest checks it).
- The `.dmg`, the first-run installer and the release step are phase 5. Without `Kibo.app`, `kibo app` opens the interface in the browser.
- No Claude co-author trailer in commits or PRs (owner rule).

## Review Focus

1. **App launched from Finder** (PATH is `/usr/bin:/bin`): `kibo` is still found in `~/.local/bin`. Tested in T1 (`finds_kibo_in_local_bin`).
2. **`kibo serve` fails** (no vault, crash before the JSON line): the owner sees its last error lines in a sheet on the window and the app quits on OK. Tested in T1 (`ready_line_*`), checked by hand.
3. **Quit while a turn runs:** SIGTERM, 5 s grace, then SIGKILL. Checked by hand (process gone, model server stopped).
4. **Link in an answer** (`https://…`) opens the browser, the window stays on Kibo. Checked by hand.
5. **Folder picker cancelled:** the dialog keeps the typed path, no error. Tested in T2.

---

### Task 1: Tauri shell in `app/`

**Files:** create `app/package.json`, `app/icon.svg`, `app/src-tauri/{Cargo.toml,build.rs,tauri.conf.json,Info.plist,capabilities/default.json,src/main.rs,icons/*}`; modify `.gitignore`.

- [ ] `main.rs`: `find_kibo()` ($KIBO_BIN → `~/.local/bin` → `/opt/homebrew/bin` → `/usr/local/bin` → PATH), `parse_ready(line)` → `(port, token)`, spawn `kibo serve` (stdout piped; stderr kept for the error dialog), window `main` on the URL, `on_navigation` sends other hosts to `open`, Option+Space shows and focuses the window, `RunEvent::Exit` → SIGTERM + wait 5 s + kill.
- [ ] The window opens at once on a local «Arrancando Kibo…» page (`app/ui/`) and navigates to the backend; a start-up error is a sheet on it (found in testing: a message dialog with no window never shows on macOS).
- [ ] `capabilities/default.json`: remote `http://127.0.0.1:*`, `core:default`, `dialog:allow-open`. `withGlobalTauri: true`.
- [ ] Icon B from `app/icon.svg` with `npx tauri icon`.
- [ ] `cargo test` for `find_kibo` and `parse_ready`.

### Task 2: native folder picker in the web interface

**Files:** modify `kibo/app/web/src/FolderDialog.tsx` (+ test), rebuild `dist/`.

- [ ] Inside the shell, an «Elegir…» button opens the native folder dialog and fills the path; a cancel leaves the field as it was. Outside the shell, no button.

### Task 3: `kibo app`

**Files:** modify `kibo/cli.py` (`app`, `serve` gets `open_browser`), test `tests/test_cli_app.py`.

- [ ] `Kibo.app` in `/Applications` or `~/Applications` → `open` it. Otherwise say so (the `.dmg` comes in the next version) and serve the interface in the browser until Ctrl+C.

### Task 4: CI, version check, README

**Files:** `.github/workflows/ci.yml` (job `shell`: `cargo test` on macOS), `tests/test_versions.py`, `README.md`.

- [ ] Build from source: `cd app && npm ci && npx tauri build` → `Kibo.app`.

### Task 5: verify

- [ ] pytest, npm test + build check, cargo test, ruff; `live_smoke` and `live_edits` (cli.py touched).
- [ ] Build `Kibo.app`, launch it, see the interface, quit and check `kibo serve` and the model server are gone.
