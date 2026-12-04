---
name: onboarding
type: skill
trigger: wiki/profile.md or wiki/preferences.md has empty sections, or the owner says "conóceme"
executor: local
version: 1
status: active
---

# Onboarding

## Purpose
Fill the owner's profile and preferences by asking short questions, one at a time.

## Inputs
- `wiki/profile.md`, `wiki/preferences.md`, and the vault (search before asking).

## Steps
1. List empty or vague sections in `profile.md` and `preferences.md`. Search the vault: the answer may already be in a source.
2. Ask **one** question at a time, in Spanish, starting with what most changes Kibo's behavior (current projects, working hours, tone, which external AIs they use).
3. After each answer, show the exact line to add and ask for confirmation. Save only confirmed lines.
4. Save the answer as a dictation-style source if it is long: ask the owner to drop it in `raw/inbox/`, or cite the conversation date in `sources` as `owner:YYYY-MM-DD`.
5. Stop after 5 questions per session, or when the owner says so. Note the remaining gaps as open questions in `profile.md`.
6. Log the action.

## Output
The updated lines, and how many gaps remain.

## Never
- Ask about health, money, relationships or ID numbers.
- Ask for passwords or keys.
- Save a line the owner did not confirm.
