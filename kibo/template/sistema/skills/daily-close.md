---
name: daily-close
type: skill
trigger: owner says "close the day", or a nightly schedule fires
executor: local
version: 2
status: active
---

# Daily close

## Purpose
Turn the day's raw activity into durable knowledge and a short recap.

## Inputs
- Today's daily note in `diario/` (create it from `sistema/templates/daily.md` if missing).
- Today's `raw/actions/YYYY-MM-DD.jsonl`.
- `kibo tool status` output (new sources, proposals, learning queue).

## Steps
1. Read the inputs. Skip anything in `privado/`.
2. Ingest any unprocessed sources listed by `status.py` (skill `ingest-source.md`).
3. Under `## Kibo log` in the daily note, write a summary of at most 8 lines.
4. Extract durable facts: decisions, preferences, people and project updates. Create or update the wiki pages following `AGENTS.md` section 4, citing the sources.
5. Write open loops and pending tasks under `## Open loops` in the daily note.
6. If the owner corrected you today, record it with `log_action.py feedback` and create a preference proposal (`--kind preference`).
7. Add new knowledge gaps from today to `wiki/learning-queue.md` as `idea`.
8. If it is Friday, run `weekly-reflect.md` as well. Otherwise, if about 10 ingests have happened since the last lint, run `kibo tool lint`.
9. Log the action.

## Output
A recap to the owner in Spanish: at most 5 lines, plus pending proposals awaiting their decision, plus at most 3 questions.

## Never
- Edit anything in owner-owned `raw/` folders.
- Save sensitive personal data unless the owner asked for it.
- Mark pages `reviewed`.
- Search the web.
