---
name: delegate-task
type: skill
trigger: a task fails the local capability or value gate in delegation.md
executor: external
version: 1
status: draft
---

# Delegate task

## Purpose
Hand a task to an external AI with the smallest useful prompt, then verify and file the result.

## Inputs
- The task as the owner stated it.
- `sistema/delegation.md` (registry and routing) and `sistema/briefing-template.md`.

## Steps
1. Privacy gate: if the task needs `privado/` or secrets, stop and do it locally or ask the owner.
2. Check `wiki/` and `raw/actions/` for an earlier answer. If one exists, reuse it.
3. Pick the executor from the registry. If none is configured or the budget is missing, ask the owner.
4. Gather the context locally: retrieve, trim and summarize. Keep only what the executor cannot guess.
5. Write the briefing using the template. Run its self-check.
6. Show the briefing to the owner and wait for approval when the budget is above the registry limit or the action changes anything outside the vault.
7. Send it with the exact call from the registry.
8. Verify the result against the sources. Mark anything unverified.
9. File useful output as a `draft` wiki page with `delegated:<executor-id>` in `sources`.
10. Log the delegation (`delegated_to`, `tokens_est`) in `raw/actions/`.

## Output
A Spanish summary of the result, what was verified, what was not, and the estimated cost.

## Never
- Send content from `privado/` or any secret.
- Retry the same briefing in a loop. Improve the briefing or ask the owner.
- Present delegated output as verified fact.
