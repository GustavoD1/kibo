# Skills index

A **skill** is a short, reusable procedure written as a note. The owner decides which skills exist; Kibo follows them step by step and proposes new ones with `create-skill.md`. Build them gradually: do a task manually a few times, then write the skill.

## Active skills

| Skill | Trigger | Executor | File |
|---|---|---|---|
| Ingest source | new file in `raw/` or "ingest" | local | `ingest-source.md` |
| Query vault | the owner asks a question | local | `query-vault.md` |
| Daily close | "close the day" / nightly schedule | local | `daily-close.md` |
| Weekly reflect | Fridays or "reflect" | local | `weekly-reflect.md` |
| Propose research | a knowledge gap worth the web | local | `propose-research.md` |
| Research topic | a research proposal is `approved` | local + web | `research-topic.md` |
| Create skill | a task repeats 3+ times | local | `create-skill.md` |
| Onboarding | profile/preferences gaps or "conóceme" | local | `onboarding.md` |
| Delegate task | task fails the local gate | external | `delegate-task.md` |
| Save chat | «Guardar en memoria» or "guarda este chat" | local | `save-chat.md` |

## How to add a skill

1. Kibo drafts it through `create-skill.md` (a proposal in `propuestas/`), or the owner copies `_template.md`.
2. Fill in the frontmatter and the steps. Be specific about inputs, outputs and stop conditions.
3. Add a row to the table above.
4. Test it with a real task and run `kibo tool eval check`. Adjust the steps where Kibo got confused.
5. Bump `version` whenever you change it.

## Rules for skills

- One skill, one job. Split big procedures.
- Name the executor (`local` or an id from `delegation.md`).
- State what the skill must never do.
- Prefer deterministic steps (engine tools via `kibo tool`, templates) over open-ended instructions.
- A skill that touches the web must require an approved proposal.
