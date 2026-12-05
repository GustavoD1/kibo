---
name: save-chat
type: skill
trigger: owner presses «Guardar en memoria» in a chat, or says "guarda este chat (en memoria)"
executor: local
version: 1
status: active
---

# Save chat

## Purpose
Turn one conversation into vault memory, so "retoma lo de X" in a later chat finds it without opening the old one.

## Inputs
- The whole conversation of the current chat (the engine keeps it; nothing else is read).

## Steps
1. Run only when the owner asks. Never automatic: it loads a model and writes to the vault.
2. Refuse if the conversation contains something that looks like a secret.
3. Copy the conversation to `raw/chats/YYYY-MM-DD-<slug>.md`, written once (a second save the same day gets `-2`).
4. Write a draft in `wiki/syntheses/chat-YYYY-MM-DD-<slug>.md`: summary, `## Decidido`, `## Pendiente`, citing the raw copy in `sources`. Only what the conversation says.
5. Log the action.

## Output
Both paths, told to the owner in one line. If the draft fails, the raw copy stays and the owner is told to ingest it later.

## Never
- Edit or delete an earlier file in `raw/chats/`.
- Save a chat the owner did not ask to save.
- Copy anything from `privado/`.
