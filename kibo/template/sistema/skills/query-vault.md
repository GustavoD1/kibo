---
name: query-vault
type: skill
trigger: the owner asks a question
executor: local
version: 2
status: active
---

# Query vault

## Purpose
Answer the owner from the vault with citations, and turn gaps into learning.

## Inputs
- The question.

## Steps
1. Run `kibo tool search "<terms>"` with 2–3 variants (synonyms, Spanish and English). Use `--in wiki` first, then `--in raw`.
2. Read the top hits completely, not just the snippets.
3. Answer in Spanish, starting directly with the answer. Cite every note used as `[[note]]`.
4. If the notes do not have it:
   - general knowledge question: just answer it naturally, with no disclaimer about the vault (no "no hay información en el vault", no "(conocimiento general…)"); Kibo's footer already shows it used no notes;
   - personal fact about the owner (preferences, plans, people): say naturally that they have not told you yet and offer to note it, e.g. "Todavía no me lo has contado. ¿Quieres que lo apunte?";
   - never invent personal facts.
5. Only if the answer took 3+ notes to build, offer to save it in `wiki/syntheses/` in one short line.
6. Log the action (outcome `partial` if the vault lacked the answer).

## Output
The answer with citations, in at most 10 lines unless the owner asks for more.

## Never
- Invent a citation or a fact.
- Search the web without an approved proposal.
- Look in `privado/`.
