---
name: create-skill
type: skill
trigger: the same kind of task appears 3+ times in raw/actions/, or the owner asks for a new skill
executor: local
version: 2
status: active
---

# Create skill

## Purpose
Turn a repeated task into a written procedure, through a proposal.

## Inputs
- The action log lines for the repeated task (at least 3), or the owner's request.
- `sistema/skills/_template.md` and `sistema/skills/_index.md`.

## Steps
Two entry points, one installer (`kibo/skills.py`):

**A. The owner asks for a skill** ("crea una skill que…", "hazme una skill…"):
1. Ask who drafts it: Kibo locally (default) or the default external AI (daily budget).
2. Draft a simple skill: name (also its /name command), description (what it does and when to use it, with the owner's words), free instructions, and two yes/no answers: may it search the web, may it write notes. Tools follow from those two answers.
3. Validate: unique name, description and instructions present, no secrets.
4. Show the owner its description and instructions (not the file) and ask: save / edit / discard. On "edit", redraft with the owner's change.
5. Only on the owner's "sí": write `sistema/skills/<name>.md`, add a row to `_index.md`, keep an applied proposal as the audit trail, log it. From the next request Kibo picks it by reading its description (Apple's on-device model), or the owner writes /name. In the app the owner can switch it off or delete it.

**B. Nightly candidates** (22:30 close):
1. The nightly analyst (an external AI if configured, see `delegation.md`) reviews the day's requests, failures and corrections, and proposes 0-3 skills only when there is a real pattern.
2. Valid candidates go to `propuestas/<date>-skills-candidatas.md`, each with its description, evidence and instructions, plus a `- [ ] Instalar` checkbox.
3. The owner ticks the ones they want in Obsidian. Kibo installs ticked candidates on its next run (or `kibo --skills`). Unticked files are archived after 7 days.

## Output
The proposal link and a one-line description of the new skill.

## Never
- Write directly into `sistema/` before approval.
- Create a skill that widens permissions (web, deletion, sending) without saying so explicitly in the proposal.
