---
name: propose-research
type: skill
trigger: a knowledge gap worth filling from the web (learning queue item, unanswered query, low-confidence page)
executor: local
version: 1
status: active
---

# Propose research

## Purpose
Ask the owner for permission to search the internet, stating exactly what will be searched.

## Inputs
- The gap: a learning-queue item, an open question, or a query Kibo could not answer.
- `wiki/learning-queue.md` and `propuestas/` (to avoid duplicates).

## Steps
1. Search the vault first with `kibo tool search` (2–3 variants, Spanish and English). If the answer is already there, stop and use it.
2. Check `propuestas/`: if a pending or rejected proposal covers the same topic, stop. If 3 research proposals are already pending, add the item to the learning queue as `idea` and stop.
3. Create the proposal: `kibo tool new_note proposal "<topic>" --kind research`.
4. Fill in every section:
   - **Why**: the signal, with a `[[link]]` to the page or question.
   - **Queries**: 1–5 exact search strings. No personal data, no names of private people, nothing from `privado/`.
   - **Allowed sites**: preferred domains (official docs, Wikipedia, reputable sources), or "any".
   - **Limit**: max pages to fetch (default 5).
   - **Expected output**: which wiki pages will be created or updated.
5. Set the learning-queue item to `proposed` and link the proposal.
6. Log the action.

## Output
One line to the owner in Spanish: `Quiero investigar X porque Y. Propuesta: [[propuestas/<file>]]. ¿La apruebas?`

## Never
- Run any search or fetch. This skill only asks.
- Put the owner's personal data, or anything sensitive, in a query.
- Re-propose a rejected topic unless the owner brings it up.
