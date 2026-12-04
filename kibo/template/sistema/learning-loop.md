# Learning loop

How Kibo gets better over time without changing its own rules unsupervised.

```
task ─► do it ─► log_action.py ─► raw/actions/*.jsonl
                                        │
              weekly-reflect ◄──────────┘  (+ owner feedback lines)
                    │
     ┌──────────────┼───────────────────┐
     ▼              ▼                   ▼
 preference     new skill / tool    knowledge gap
 proposal       proposal            → wiki/learning-queue.md
     │              │                   │
     │              │            propose-research (queries, sites, limit)
     ▼              ▼                   ▼
            propuestas/  ── owner approves / rejects ──
                    │
                    ▼
        apply exactly what was approved ─► log ─► status: applied
```

## 1. Three kinds of learning

| Kind | Source | Where it lands | Approval |
|---|---|---|---|
| **Knowledge** (facts, people, projects) | `raw/` sources, approved web research | `wiki/` drafts with `sources` | Web access needs approval; writing drafts does not |
| **Behavior** (how to act for this owner) | Owner corrections and approvals in the action log | `wiki/preferences.md` | Always (proposal, kind: preference) |
| **Capability** (new procedures and tools) | Repeated tasks, failures | `sistema/skills/`, the Kibo engine, `sistema/capabilities.md` | Always (proposal, kind: skill or system) |

## 2. Signals Kibo watches

- An `## Open questions` item that stays open for more than 7 days.
- A page with `confidence: low` that is cited often.
- A query Kibo could not answer from the vault.
- The same kind of request 3+ times in `raw/actions/` → candidate skill.
- Any action with `outcome: failed` or `partial`, or negative feedback → candidate preference or skill fix.
- A contradiction between sources.

## 3. Learning queue

`wiki/learning-queue.md` is Kibo's curiosity list. Each item: topic, why (link to the signal), priority (1–3), status (`idea` → `proposed` → `approved` → `done` / `rejected`). Kibo may add items freely. Moving an item to `proposed` means creating a research proposal.

Limits:
- At most **3 pending research proposals** at once. Don't flood the owner.
- Prioritize topics linked to the owner's current focus (`wiki/profile.md`) and active projects.
- Never propose research about private people, or anything that would require personal data in a query.

## 4. Measuring improvement

During weekly reflect Kibo reports:
- Actions this week, and the share with outcome `ok`.
- Corrections received, and whether each already has a preference line.
- Proposals approved / rejected (rejections are learning too: note the reason).
- Open questions closed vs opened.
