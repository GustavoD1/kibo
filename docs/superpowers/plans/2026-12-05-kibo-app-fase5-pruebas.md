# Kibo app, fase 5 (cierre): lo que quedó sin probar y dos fallos — Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans), after PR #10. Final review at the end.

**Goal:** Everything phase 5 left unverified is tested on the real app, and the two problems found are fixed, before phase 6.

**Architecture:** A test-only cargo feature `e2e` lets the real window be driven without a person: the shell runs `app/e2e/drive.js` in every page and appends each `document.title` it sets to a log. `app/e2e/run.sh` builds that app, runs it in a throwaway `HOME` and checks the log. The release workflow also runs on pull requests that touch the app, as a rehearsal that publishes nothing.

**Spec:** `docs/superpowers/specs/2026-12-04-kibo-app-design.md` §9; plan `2026-12-05-kibo-app-fase5-dmg.md`.

## Global Constraints

- Releases never enable `e2e` (it is off by default and the release workflow does not pass it).
- No Claude co-author or attribution in commits or PRs.

## Review Focus

1. **Owner types a relative folder** in the welcome screen: refused with «Escribe la ruta completa…» (found by the e2e run: `kibo init` resolved it against the app's working folder). Tested in `cargo test` and `run.sh welcome`.
2. **The app dies without quitting** (SIGTERM, crash, SIGKILL): `kibo serve --exit-with-parent` notices it is re-parented and shuts down gracefully. Tested in pytest and `run.sh` (`stop_app`).
3. **A local `.dmg` build hangs** waiting for permission to script Finder: `npm run build` sets `CI=true`.

---

### Task 1: `kibo serve` follows the app
- [ ] `exit_with_parent(ppid, interval, getppid, stop)` in `kibo/cli.py`; `serve --exit-with-parent` starts it; the shell passes the flag. pytest with a fake `getppid`.

### Task 2: local `.dmg` and release rehearsal
- [ ] `app/package.json` `build` = `CI=true tauri build --ci`; README and the release workflow use it.
- [ ] `release.yml` also on `pull_request` (paths `app/**`, the workflow): checks versions, builds, uploads `shell/` and `dist/` as an artifact; the tag check and `gh release create` only on a tag.

### Task 3: real-window checks
- [ ] Feature `e2e`, `app/e2e/drive.js`, `app/e2e/run.sh`: `welcome` (relative and non-empty folders refused, vault created, interface, external link to the browser, Option+Space registered) and `update` (v → v+1 from a local server, relaunch, Core matched).
- [ ] Vault folder must be a full path (`full_folder`); steps run from `HOME`.

### Task 4: verify
- [ ] pytest, npm test + build, cargo test, ruff, `live_smoke`, `live_edits`, `run.sh all`; PR with the release rehearsal green; download its `.dmg` and open it.
