# Briefing template (compressed prompts)

Use this exact structure whenever you delegate. Target: under about 400 tokens, plus excerpts only when the task truly needs them.

```
GOAL: one sentence describing the outcome, not the process.
CONTEXT: up to 5 bullets with facts the executor cannot guess. Current state + problem.
INPUTS: file paths or trimmed excerpts (mark each with its path).
CONSTRAINTS: language, style, scope limits, forbidden actions.
OUTPUT: exact format (e.g. unified diff, 5 bullets, JSON with these keys) and max length.
DONE WHEN: acceptance criteria the result must meet.
BUDGET: max tokens or time. Stop and report if exceeded.
```

## Compression rules

- Cut pleasantries, backstory and repeated information.
- Replace long history with a one-line state: "Current state: X. Problem: Y."
- Use identifiers (paths, function names, ids) instead of descriptions.
- Prefer lists to prose. Use consistent abbreviations.
- Include owner preferences from `wiki/preferences.md` only if they change the output.
- Never include anything from `privado/`, secrets, or personal data that the task does not need.
- Ask for the smallest useful output (patch, bullets, table) instead of a full document.

## Self-check before sending

- [ ] Could a stranger do the task from this briefing alone?
- [ ] Is every line needed? Remove one line and see if the task still works.
- [ ] Is the output format unambiguous?
- [ ] Does it contain nothing private?

## Example (filled)

```
GOAL: Find why kibo/vaulttools/lint.py reports a false "broken link" for aliases like [[note|alias]].
CONTEXT:
- Python 3, stdlib only. Vault of Markdown files.
- Links are parsed with a regex in extract_links().
- Repro: wiki/example.md contains [[concept-x|X]]; concept-x.md exists.
INPUTS: kibo/vaulttools/lint.py lines 40-70 (excerpt below)
CONSTRAINTS: keep stdlib only; do not change the report format.
OUTPUT: unified diff only, max 30 lines.
DONE WHEN: alias, heading (#) and path links all resolve correctly.
BUDGET: 2k tokens.
```
