# Kibo app, fase 5: `.dmg`, primer arranque y release — Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans), as phases 2–4: cheaper than one subagent per task. Final review at the end.

**Goal:** A new Mac goes from the `.dmg` (or `kibo app`) to a working Kibo with no terminal: the shell installs `uv`, Kibo Core of its own version, the vault and the models; keeps Core at its version; updates itself; and every release ships the `.dmg`.

**Architecture:** The shell's local page (`app/ui/index.html`) becomes the start-up screen and drives everything through four Tauri commands (`setup_state`, `run_step`, `start`, `stop`) that only the local page may call (app manifest + a `local` capability). The page decides: welcome steps if `kibo` or the vault is missing, then the updater check, then `start`, then the version check, then it moves to the backend URL. `kibo app` (Python) downloads the same-version `.dmg` from the release and copies `Kibo.app` into `~/Applications`. The release workflow builds the `.dmg` and the signed updater tarball and writes `latest.json`.

**Tech Stack:** Tauri 2 (`tauri-plugin-updater`, `tauri-plugin-process`, dialog), Rust, plain HTML/JS in `app/ui`, Python stdlib (`urllib`, `hdiutil`, `ditto`), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` §9, §11 step 5.

## Global Constraints

- `.dmg` unsigned in v1 (owner, 2026-12-04); README explains right click → Abrir or `xattr -dr com.apple.quarantine`.
- Kibo Core is installed at **the app's version**: `uv tool install --python 3.13 --force <wheel of vX.Y.Z from the release>`.
  *(Decisión mía: the release wheel instead of `git+https://…@vX.Y.Z`: uv needs the `git` command for git URLs, and on a Mac without the Xcode command line tools `/usr/bin/git` only opens the install dialog. Same version, same code.)*
- Editable Core (`editable` in `~/.local/share/uv/tools/kibo/uv-receipt.toml`): no version comparison, no offer.
- `tauri.conf.json` version = `Cargo.toml` = `pyproject.toml` (pytest) = release tag (release workflow).
- Updater key (owner said yes, 2026-12-05): `~/.tauri/kibo-updater.key`, no password, GitHub secret `TAURI_SIGNING_PRIVATE_KEY`; public key in `tauri.conf.json`. Endpoint `https://github.com/GustavoD1/kibo/releases/latest/download/latest.json`. Updater artifacts only in the release build, so a local `npx tauri build` needs no key.
- The backend page (`http://127.0.0.1:*`) may not call the setup commands; only the local page.
- No Claude co-author or attribution in commits or PRs.

## Review Focus

1. **Offline first launch / GitHub down:** the updater check must not block the start (timeout, errors ignored); a failed step shows its last lines and a «Reintentar» button, never a dead window. Checked by hand (updater with no network).
2. **Folder for the vault not empty and not a vault:** `kibo init` refuses; the page shows its message and lets the owner pick again. Checked by hand.
3. **Long model download:** progress shows the `NN%` lines of the download, not a frozen bar. Checked by hand (`kibo setup --descargar` on this Mac, models cached).
4. **`kibo app` with no release for this version (editable dev build, offline):** says so and falls back to the browser, as today. Tested in T3.
5. **Owner declines matching versions:** Kibo opens anyway with the installed Core. Checked by hand.

---

### Task 1: `.dmg` bundle and the start-up commands

**Files:** `app/src-tauri/{tauri.conf.json,Cargo.toml,build.rs,src/main.rs,capabilities/*.json}`, `app/ui/index.html`.

**Interfaces (Rust → page, via `window.__TAURI__.core.invoke`):**
- `setup_state() -> {app_version, uv: bool, kibo: bool, vault: string|null, editable: bool}` — vault from `~/.config/kibo/config.toml` (`vault = "…"`, must still be a folder).
- `run_step(step: "uv"|"kibo"|"vault"|"models"|"test", arg: string|null) -> i32` (exit code); every output line (split on `\n` and `\r`) is emitted as event `setup-line`.
  - `uv`: `/bin/sh -c "curl -LsSf https://astral.sh/uv/install.sh | sh"`; `kibo`: `uv tool install --python 3.13 --force https://github.com/GustavoD1/kibo/releases/download/v{V}/kibo-{V}-py3-none-any.whl`; `vault`: `kibo init <arg>`; `models`: `kibo setup --descargar`; `test`: `kibo tool status`.
- `start() -> {url, version}` (starts `kibo serve`; on error shows the sheet and quits, as today); `stop()`.

- [ ] `bundle.targets = ["app", "dmg"]`; `find_kibo` becomes `find_bin(name, …)` (used for `uv` too); `cargo test` for `find_bin`, `vault_from_config`, `is_editable`, `split_lines`.
- [ ] `build.rs` app manifest with the four commands; capability `local` (no `remote`): `core:default`, `dialog:allow-open`, `updater:default`, `process:allow-restart`, the four `allow-*`. `default.json` stays remote-only.
- [ ] Page: welcome (what will happen + vault folder, default `~/kibo-vault`, «Elegir…») → steps with an overall bar and the live line → on error, last lines + «Reintentar». Then the version offer when `version != app_version && !editable`: «Igualar» (stop, step `kibo`, start) or «Ahora no». Then `location.replace(url)`.

### Task 2: shell updater

**Files:** `app/src-tauri/{Cargo.toml,tauri.conf.json,src/main.rs}`, `app/ui/index.html`.

- [ ] Generate the key (`npx tauri signer generate --ci -p "" -w ~/.tauri/kibo-updater.key`), set the secret with `gh secret set`, put the public key in `plugins.updater`.
- [ ] Page, before `start`: `updater.check({timeout: 5000})`; if there is an update, ask «Hay Kibo vX. ¿Actualizar ahora?» → `downloadAndInstall()` → `process.relaunch()`. Errors are ignored.

### Task 3: `kibo app` installs the `.dmg`

**Files:** `kibo/cli.py`, `tests/test_cli_app.py`.

**Interfaces:** `install_app(version: str) -> Path | None` (asks; downloads `Kibo_{V}_aarch64.dmg` from release `v{V}` with `urllib`, `hdiutil attach -nobrowse -readonly -mountpoint <tmp>`, `ditto` into `~/Applications/Kibo.app`, detach).

- [ ] Tests: declined → no download, browser fallback; download error (HTTP 404) → message, browser fallback; accepted → `hdiutil attach`, `ditto …/Kibo.app ~/Applications/Kibo.app`, `hdiutil detach`, then `open`.

### Task 4: release workflow and README

**Files:** `.github/workflows/release.yml`, `README.md`.

- [ ] Check the tag against `app/src-tauri/tauri.conf.json`; `npm ci` in `app/`; `npx tauri build --ci --config '{"bundle":{"createUpdaterArtifacts":true}}'` with the key secret; write `latest.json` (`version`, `pub_date`, `platforms.darwin-aarch64.{signature,url}`); upload `dist/*`, the `.dmg`, `Kibo.app.tar.gz(.sig)` and `latest.json` in the same `gh release create`.
- [ ] README: install with the `.dmg`, opening an unsigned app the first time, what the first launch does, `kibo app`.

### Task 5: verify

- [ ] `uv run pytest`, `npm test` + `npm run build` in `kibo/app/web`, `cargo test`, `uvx ruff@0.17.6 check .`, `live_smoke.py` and `live_edits.py` (cli.py touched).
- [ ] `npx tauri build` → mount the `.dmg`, copy `Kibo.app` to `~/Applications`, open it: interface loads (editable Core: no offer). Welcome screens with a temporary `HOME`-less check: run with `KIBO_BIN` pointing nowhere is not possible from Finder, so test the steps through a debug flag only if cheap; otherwise say what was not tested.
- [ ] Final review, PR, CI green.
