# Security policy

Kibo reads your notes and the folders you open it in, so security problems matter even in an early project.

## Reporting a problem

Report it **privately** through a
[GitHub security advisory](https://github.com/GustavoD1/kibo/security/advisories/new). Please do not open a public
issue for it.

Include what you did, what Kibo did, and your Kibo version (`uv tool list`). Never send real passwords, keys or
private notes: a made-up example that shows the problem is enough.

You will get an answer as soon as possible. Once a fix is released, the advisory is published with credit to you,
unless you prefer otherwise.

## What counts

Anything that breaks the promises in the README's [Safety](README.md#safety) section, for example:

- folder mode reading or writing outside the folder it was opened in, or reading secret files;
- anything reading `privado/` in the vault;
- a write or deletion that happens without your confirmation, or that `/deshacer` cannot undo;
- personal data or vault content sent to the web or to an external AI without you asking for it;
- text inside a file, page or note that makes Kibo follow it as an instruction.

## Supported versions

Only the latest release gets security fixes.
