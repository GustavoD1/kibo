# Contributing

Thanks for helping. Kibo is early, so bug reports from real Macs (especially your RAM tier) are the most useful
contribution: open an [issue](https://github.com/GustavoD1/kibo/issues/new/choose) with the form.

## How changes land

- `main` always works. Nobody pushes to it directly, maintainers included.
- One branch per change, named `feat/…`, `fix/…`, `docs/…` or `chore/…`, with one commit per piece of the change.
- One pull request per branch, opened when the change is complete. If it fixes an issue, say `Fixes #N`.
- It is merged with a merge commit once CI (`tests` and `lint`) is green, and the branch is deleted.

## Before opening a pull request

```bash
uv sync
uv run pytest                        # fast tests, no models (this is what CI runs)
uvx ruff@0.17.6 check .              # lint (also in CI)
uv run python tests/live_smoke.py    # live tests: need the models and port 8080 free (close any other `kibo`)
uv run python tests/live_edits.py
```

CI cannot run the live tests (they need several GB of models), so run them locally when you change how Kibo
talks to the models, the router or folder mode.

## Versions and releases

Versions follow `MAJOR.MINOR.PATCH`. A release is published by pushing a tag `vX.Y.Z` that matches the version in
`pyproject.toml`; the release workflow tests, builds and publishes it.
