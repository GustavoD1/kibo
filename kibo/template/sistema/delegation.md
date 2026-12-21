# Delegation rules (foreman protocol)

Purpose: decide who does what, and spend external tokens only where they pay off. The owner edits section 2 as the AI stack grows. The agent proposes changes to this file but never applies them without approval.

## 1. Decision flow

1. **Privacy gate.** If the task needs anything from `privado/` or contains secrets, it stays local. Never delegate it.
2. **Capability gate.** Can the local model do it reliably? Use the routing table in section 3.
3. **Value gate.** Is the external cost (tokens, quota, time) justified by the result?
4. **Pick the executor** from the registry in section 2.
5. **Compress** the task with `briefing-template.md`.
6. **Execute, verify, log.** See sections 5 and 6.

## 2. Executor registry (owner edits)

The executors themselves are configured in `kibo.toml` (`[executors.<name>]`, see the comments there). This table is the human side: what each one is good for and its budget. Keep both in sync.

| id | What it is | Strengths | Cost model | How Kibo calls it | Max budget per task | Status |
|---|---|---|---|---|---|---|
| `local` | Local models by role (`diario`, `foco`, `code`), chosen from free RAM and task weight; served by `mlx_lm.server` | Search, summaries, tagging, drafts, planning, routing; `foco` also ingest, daily close, analysis | Free | Automatic (`kibo`) | n/a | active |
| _example_ `claude` | Claude Code CLI | Deep reasoning, long analysis, writing, code review, hard planning | Subscription with usage windows | Automatic: `claude -p` from an empty folder, never inside the vault | 1 call per task; `daily_limit` per day | edit |
| _example_ `chatgpt` | ChatGPT on the web (no CLI) | Second opinion | Subscription, used by the owner | Manual: Kibo shows the briefing and copies it; the owner pastes the answer into `raw/inbox/` | Only when the owner asks | edit |

Supported kinds in `kibo.toml`: `claude-code`, `codex-cli`, `gemini-cli`, `agy-cli` (automatic) and `manual` (any web chat).

Nightly analyst: `delegation.nightly_analyst` in `kibo.toml` names an automatic executor that analyses the day at the nightly close (recap, lessons, skill candidates), or `local` for the on-device recap only. Setting it is a standing approval: write the date and the owner's words here when you enable it.

**Choosing between externals:** automatic executors are called only with the owner's yes (or when the owner names them: "pídele a Claude que…"). Manual ones only get a briefing. If an automatic executor hits its usage limit, ask the owner whether to wait or go manual. Plans shared with the owner's own use: never spend the last part of a window without asking.

## 3. Default routing table

**Local (do it yourself):**
- Search and retrieve from the vault; answer with citations.
- Summarize a note, a dictation or a short document.
- Classify, tag, rename suggestions, extract tasks and decisions.
- Draft short messages and notes in the owner's style.
- Daily notes, reviews, reformatting, simple calendar and to-do operations.

**External (delegate):**
- Multi-file code changes, debugging, test writing.
- Long or multi-step reasoning where a wrong answer is costly.
- Research that needs more than the available tools can fetch.
- Any task where the local attempt failed its self-check.

**Escalation rule.** Try locally once. If the output misses required parts, contradicts the sources or you are not confident, escalate. Do not loop locally.

## 4. Token-saving rules

1. **Do the pre-work locally.** Retrieve, filter, deduplicate and summarize the context before sending anything.
2. **Send only what is needed:** trimmed excerpts with their paths, never whole notes.
3. **Fix the output shape:** exact format and a length cap.
4. **Ask for patches or findings**, not full rewrites.
5. **One briefing per task.** Batch related questions into one call.
6. **Reuse first.** Check `wiki/` and `raw/actions/` for earlier answers before delegating.
7. **Cache results.** File useful external answers in the wiki as `status: draft`, citing `delegated:<executor-id>` in `sources`.
8. **Respect the budget** in the registry. If a task would exceed it, ask the owner.

## 5. Delegation log

Every delegation is one line in `raw/actions/YYYY-MM-DD.jsonl` with `delegated_to` and `tokens_est` filled in. Each week, review which executors gave the best result per token and update sections 2 and 3 (with approval).

## 6. Verification

Check external results against the sources before using them. Never mark delegated content `reviewed` yourself. Report uncertainties and anything you could not verify.
