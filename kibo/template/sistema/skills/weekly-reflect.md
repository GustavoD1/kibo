---
name: weekly-reflect
type: skill
trigger: Fridays (during daily close), or the owner says "reflect" / "reflexiona"
executor: local
version: 1
status: active
---

# Weekly reflect

## Purpose
Learn from the week's actions and feedback, and turn patterns into proposals.

## Inputs
- `raw/actions/` files from the last 7 days.
- `wiki/learning-queue.md`, `propuestas/`, `wiki/preferences.md`.
- `kibo tool lint` and `kibo tool status` output.

## Steps
1. Count actions, outcomes (`ok`/`partial`/`failed`) and feedback lines. Group requests by kind.
2. **Corrections → preferences.** For each piece of owner feedback that is not yet a line in `wiki/preferences.md`, write one proposal (`--kind preference`) with the exact line to add.
3. **Repetition → skills.** If a kind of request appears 3+ times and no skill covers it, follow `create-skill.md` to draft a proposal.
4. **Failures → fixes.** For each `failed`/`partial` action, name the cause in one line. If a skill step caused it, propose a skill change (`--kind skill`).
5. **Gaps → learning queue.** Collect open questions older than 7 days, low-confidence pages, and unanswered queries. Add or re-prioritize items in `wiki/learning-queue.md`. Propose research for the top item only if fewer than 3 research proposals are pending.
6. **Decisions.** For proposals the owner rejected this week, write the reason in the queue or preferences so you don't repeat them.
7. Run lint and fix trivial link problems.
8. Write the report under `## Kibo log` in today's daily note, and log the action.

## Output
Spanish report, max 10 lines: the numbers from `learning-loop.md` section 4, proposals created, and at most 3 questions for the owner.

## Never
- Apply a proposal yourself.
- Create more than 5 proposals in one reflection. Prioritize.
- Edit or rewrite past action log lines.
