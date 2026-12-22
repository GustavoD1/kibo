# Kibo

**A local-first personal assistant for your Mac.** Kibo answers and works with AI models that run on your own
machine, keeps what it learns in a vault of plain Markdown notes (an Obsidian vault), and only hands the hard parts
to an external AI (Claude Code, Codex, Gemini CLI or any web chat) when you say yes.

> Status: **alpha**. It runs on macOS with Apple Silicon. The interface speaks Spanish; write or speak in English
> and it answers in English. Windows and Linux are planned (see [Platforms](#platforms-roadmap)).

## What Kibo is for

Kibo is a "foreman": it does the everyday work itself, for free and in private, and plans and delegates the rest.

- **Answers from your own notes**, with citations, without sending your notes to anyone.
- **Work on a folder**: run `kibo` inside a project or a folder of documents. It explores code, reads PDF, Word,
  Excel, PowerPoint and `.zip` files, and creates, edits, renames, moves or deletes files and folders. Every
  change is shown first and made only after your yes, and `/deshacer` undoes it.
- **Documents from a sentence**: Word, PDF, Excel (with formulas) and PowerPoint.
- **Current questions** («¿qué ha pasado hoy con…?»): it searches the web, reads a few pages and cites them.
- **Delegation with a budget**: «pídele a Claude que…» sends a short, privacy-checked briefing to an external AI;
  «planifica X» splits a goal into steps and decides who does each one.
- **Your projects, where you left them**: «¿por dónde íbamos con…?» reads that project's note with a local model and
  tells you the next step. That chat stays on your Mac: it cannot be sent to an external AI or to the web.
- **Code work by OpenCode, locked up**: «pídele a OpenCode que…» gives it a copy of the folder and a local model;
  what it changes comes back as proposals.
- **Voice**: dictation (Ctrl+R) and answers read aloud (Ctrl+T), all on your Mac.
- **It learns**: your corrections (`/mal`) become preference proposals, a nightly close digests the day, and
  repeated tasks become skills. Nothing changes its rules without your approval.

## How it works

| Piece | What it does |
|---|---|
| **Kibo Core** (`kibo`) | The terminal chat. Run inside a folder, it also works on that folder. |
| **Local models by role** | `diario` (fast), `foco` (the strongest that fits) and optionally `code`. One is picked per request from free RAM and how hard the task is. They are served with [MLX](https://github.com/ml-explore/mlx-lm) or, for a `.gguf` file, with [llama.cpp](https://github.com/ggml-org/llama.cpp), one at a time, and unloaded when idle. |
| **Apple Neural Engine** (optional) | Apple's on-device model works out what a sentence needs (web, folder, plan) and answers simple questions without extra RAM. On macOS 26 or newer the system also transcribes your voice. |
| **The vault** | Your memory: `wiki/` (what Kibo knows, with sources), `raw/` (your sources, untouched, and dictations), `diario/`, `propuestas/` (what Kibo asks you to approve) and `sistema/` (rules, skills, templates). `privado/` is never read. |
| **Skills** | Markdown procedures in `sistema/skills/`. The basic ones come included: ingest a source, answer from the vault, daily close, weekly reflection, onboarding («conóceme»), research proposals, delegation, and **create-skill** to make new ones. |
| **External AIs** | Configured in `kibo.toml`. They never see your vault: only a short briefing with a few excerpts, after a privacy check and your yes. |

`AGENTS.md` in the vault is the operating manual every agent follows: Kibo, and also Claude Code, Codex or Gemini
CLI if you open them in the vault.

## Requirements

| | Needed | Notes |
|---|---|---|
| Mac | Apple Silicon (M1 or newer) | MLX runs only on Apple Silicon |
| RAM | 16 GB minimum, 24 GB or more recommended | `kibo init` picks models for your RAM ([table](#models-by-ram)) |
| Disk | About 10–25 GB free | for the local models, depending on your RAM tier |
| macOS | 14 (Sonoma) or newer | macOS 26 with Apple Intelligence turned on enables the Neural Engine features |
| [uv](https://docs.astral.sh/uv/) | yes | installs Kibo and its own Python 3.13 |
| git | yes | the vault is a git repository (it comes with the Xcode command line tools) |
| [Homebrew](https://brew.sh) | recommended | the easy way to install uv |

Optional:

- **Xcode command line tools** (`xcode-select --install`): git, and the compiler for the Neural Engine helper.
- **whisperkit-cli** (`brew install whisperkit-cli`): dictation on macOS 14 and 15, or in a language macOS has not
  downloaded. On macOS 26 or newer Kibo uses the system's own recognizer, which writes while you speak; WhisperKit
  downloads Whisper (~630 MB) and takes a minute or two to get ready the first time.
- **[Obsidian](https://obsidian.md)**: to browse and edit the vault as a wiki and tick proposals.
- **An external AI CLI**, logged in: `claude` (Claude Code), `codex`, `gemini` or `agy` (Antigravity). Without one,
  Kibo can still prepare a prompt for you to paste into any web chat.
- **llama.cpp** (`brew install llama.cpp`): to use `.gguf` models. **OpenCode** (`brew install opencode`): for code work
  on a folder; it needs a `.gguf` model in the `code` role.

## Getting started

1. **Install uv** (skip if you have it):

   ```bash
   brew install uv
   ```

2. **Install Kibo**:

   ```bash
   uv tool install --python 3.13 git+https://github.com/GustavoD1/kibo
   ```

3. **Create your vault.** This copies the template, picks models for your RAM, detects the AI CLIs you have,
   writes `kibo.toml` and makes the first git commit:

   ```bash
   kibo init ~/kibo-vault
   ```

4. **Download the models.** This downloads the local models (several GB), the semantic search model and the
   voices, and builds the Neural Engine helper if your Mac supports it:

   ```bash
   kibo setup --descargar
   ```

5. **Optional extras:**

   ```bash
   brew install whisperkit-cli        # dictation (Ctrl+R) before macOS 26
   kibo setup --nightly 22:30         # nightly close every day at 22:30 (launchd)
   ```

6. **Start talking:**

   ```bash
   kibo
   ```

   Type `/` to see the commands. Say «conóceme» and Kibo asks a few questions to fill in `wiki/profile.md`.

7. **Use it on a folder:** `cd` into any project or documents folder (not your home folder) and run `kibo`.

To check that everything is in place: `kibo --estado` (RAM, models, what is loaded) and `kibo tool status` (the
vault).

### Configuration

Everything lives in `kibo.toml` in your vault, with comments: the models per role, the external AIs
(`[executors.*]`), the daily limit of calls to them (`[delegation] daily_limit`), web answers (`[web]`), the voice
(`[voice]`) and your projects (`[projects]`). Kibo reads it on every start.

**Projects.** By default they are the notes in `wiki/projects/`. To use other folders of Markdown notes (one note per
project), and to say where each project lives:

```toml
[projects]
notes = "~/my-notes"          # a folder, or a list of folders

[projects.folders]
my-app = "~/code/my-app"       # note name (without .md) = its folder
```

## Everyday use

| Command | What it does |
|---|---|
| `kibo` | The chat, working on the current folder when you are in one (not your home folder or the vault) |
| `kibo "pregunta"` | One request, no chat |
| `kibo core [carpeta]` | The chat on another folder |
| `kibo --estado` / `kibo --parar` | RAM and loaded model / stop the model server and free its RAM |
| `kibo --voz [--hablar]` | Dictate one request or a note («apunta …»); `--hablar` reads the answer aloud |
| `kibo --consolidar` | Run the nightly close now |
| `kibo --skills` | Install the skill candidates you ticked in Obsidian |
| `kibo --mal "texto"` / `--bien "texto"` | Correct or confirm the last answer |
| `kibo tool status` / `search` / `lint` / `index` … | Vault tools |

Inside the chat:

| | |
|---|---|
| `/modelo` | Choose the model: auto, apple, a local one or an external AI (`@name` for a single message) |
| `/plan <objetivo>` | Plan a goal and delegate it step by step |
| `/deshacer` | Undo the last batch of file changes (folder mode) |
| `/contexto`, `/arbol` | What Kibo knows about the folder, and its tree (folder mode) |
| `/fuentes`, `/detalles` | The notes behind the last answer, and how Kibo decided |
| `/mal`, `/bien` | Correct or confirm the last answer |
| `/voz`, `/hablar`, `/callar` | Dictate (Ctrl+R), read answers aloud (Ctrl+T), stop reading |
| `/skills`, `/estado`, `/nuevo`, `/limpiar`, `/ayuda`, `/salir` | |

A `KIBO.md` file in a folder gives Kibo standing instructions for that folder.

## Models by RAM

`kibo init` writes the models into `kibo.toml` from `kibo/models.py`. Edit it to use any MLX model.

| Mac RAM | diario | foco | code (Kibo Core) |
|---|---|---|---|
| 16 GB | Qwen3.5 4B | Qwen3.5 9B | — (uses foco) |
| 24 GB | Qwen3.5 9B | Gemma 4 26B-A4B | Qwen3 Coder 30B-A3B (3-bit) |
| 32 GB | Qwen3.5 9B | Gemma 4 26B-A4B | Qwen3 Coder 30B-A3B |
| 36–48 GB | Qwen3.5 9B | Qwen3.5 35B-A3B | Qwen3 Coder 30B-A3B |
| 64 GB | Qwen3.5 9B | Qwen3.5 35B-A3B | Qwen3 Coder Next |
| 96 GB+ | Qwen3.5 9B | Qwen3.5 122B-A10B | Qwen3 Coder Next |

**A GGUF model** works in any role: give the path of the file, and Kibo serves it with `llama-server` instead of MLX.

```toml
[models.code]
model = "~/models/some-model-Q4_K_M.gguf"
gb = 8                # peak memory, measured or estimated
label = "Some model"
context = 32768       # the default for .gguf
```

Only the 24 GB values for Qwen3.5 9B and Gemma 4 26B are measured; the rest are estimates. PRs with measurements
are welcome.

## External AIs

Configured in `kibo.toml` under `[executors.<name>]`:

| kind | Example | How Kibo uses it |
|---|---|---|
| `claude-code` | Claude Code (Pro/Max) | `claude -p` from an empty folder, real token usage, optional web search |
| `codex-cli` | OpenAI Codex | `codex exec`, read-only sandbox *(untested)* |
| `gemini-cli` | Gemini CLI | `gemini -p` *(untested)* |
| `agy-cli` | Gemini through Antigravity's CLI | `agy -p` inside `sandbox-exec`: it cannot read your files, write outside its own state or open apps. macOS only. `model` picks one |
| `manual` | ChatGPT, Gemini or Claude on the web | Shows the prompt and copies it to your clipboard |

## Safety

- **Folder mode only sees the folder you open it in.** Paths outside it (including through symlinks), secret
  files (`.env`, keys, credentials, databases) and the vault's `privado/` are refused in code, not just in the
  prompt. It refuses to open your home folder or `/`. Text inside files is data, never instructions.
- **Every write is proposed first.** After the answer Kibo shows each change (a coloured diff for text and code,
  the extracted text for documents, the name and size for a deletion) and writes it only when you answer `s` (or
  `t` for all). The previous version goes to `.kibo/backups/` in that folder (ignored by git) and `/deshacer` puts
  the last batch back, even after restarting. It never writes inside `.git/` or `.kibo/` and never runs commands.
- **The vault has rules in code** (the vault guard): the agent writes only drafts in `wiki/` and proposals in
  `propuestas/`, your sources in `raw/` are never changed, and `privado/` does not exist for it.
- **The web** is used to answer your questions; queries carry only the topic, never personal data.

- **OpenCode works in a cage** (`sandbox-exec`, macOS only). It gets a copy of the folder without secret files or
  `.git/`, a clean environment and no internet: only the local model's port. It can run commands there, such as your
  tests, but it cannot read the rest of your files, write outside its copy, open apps or stop other programs. Its
  changes are shown to you like any other, and a file you changed meanwhile is left alone.
- **Chats with project notes from outside the vault stay local**: no external AI, no web search.

Found a way around any of this? Report it privately: see [SECURITY.md](SECURITY.md).

## Vault layout

```
AGENTS.md      the rules every agent follows (also read by Claude Code, Codex, Gemini CLI)
kibo.toml      your models, external AIs and settings
wiki/          what Kibo knows, with sources (profile, preferences, people, projects, concepts…)
raw/           your sources (immutable), dictations, action log
propuestas/    what Kibo asks you to approve
diario/        daily notes
sistema/       skills, templates, evals
privado/       never read, indexed or sent
```

## Development

```bash
git clone https://github.com/GustavoD1/kibo && cd kibo
uv sync
uv run pytest                         # fast tests, no models
uv run python tests/live_smoke.py     # the chat with the real models and the web (Claude is simulated)
uv run python tests/live_edits.py     # folder mode: creates, edits and deletes files in a temporary copy
uv run python tests/live_worker.py    # OpenCode in its cage fixes a planted bug (needs a .gguf in [models.code])
uv tool install --python 3.13 --editable . --force   # use your checkout as the `kibo` command
```

The live tests need the models downloaded and nothing else using port 8080 (close any other `kibo` first). They
run on a made-up sample folder (`tests/sample.py`) and never write to your vault. How changes land (branches, pull
requests, releases) is in [CONTRIBUTING.md](CONTRIBUTING.md).

## App

A desktop app with two modes, Chat and Core. Its backend and its interface ship in this package; `Kibo.app` is a
thin native shell (Tauri, in `app/`) that starts `kibo serve`, shows it in its own window with a Dock icon, and
stops it when you quit. Apple Silicon only, macOS 13 or later.

**Install it from the terminal** (recommended): once Kibo is installed (see [Getting started](#getting-started)),

```bash
kibo app              # opens Kibo.app; if it is missing, offers to download it into ~/Applications
```

It downloads the `.dmg` of the same version as your `kibo` from its release and copies `Kibo.app` into
`~/Applications`. Answer no, or with no release for your version, and it opens the same interface in your browser
(Ctrl+C to close).

**Or with the `.dmg`**: download `Kibo_X.Y.Z_aarch64.dmg` from the
[latest release](https://github.com/GustavoD1/kibo/releases/latest) and drag Kibo to Applications. The app is not
signed by Apple yet, so the first time macOS refuses to open it. Either right-click Kibo in Applications →
**Abrir** → **Abrir**, or remove the quarantine flag once:

```bash
xattr -dr com.apple.quarantine /Applications/Kibo.app
```

On a Mac without Kibo, the first launch shows a welcome screen and, with a progress bar: installs `uv` (official
installer) and Kibo Core of the app's own version, creates your vault in the folder you choose (`kibo init`),
downloads the models for your RAM (`kibo setup --descargar`, several GB) and runs a quick check.

**Updates.** On launch the app checks for a new version and offers to update itself. If your `kibo` has another
version than the app, it offers to install Kibo Core of the app's version, so both always match. With an editable
install (`uv tool install -e .`, for development) it never compares or offers anything. macOS asks again for the
microphone after each update of an unsigned app.

**Build it from a clone** (needs Rust: `brew install rustup && rustup default stable`):

```bash
cd app && npm ci && npm run build    # → src-tauri/target/release/bundle/{macos/Kibo.app,dmg/Kibo_X.Y.Z_aarch64.dmg}
cp -R src-tauri/target/release/bundle/macos/Kibo.app ~/Applications/
```

`npm run build` runs `tauri build` as CI does, skipping the step that lays out the `.dmg` window through Finder
(it would wait for permission to control Finder). `app/e2e/run.sh` drives the real window with no one at the keyboard
(first launch, an external link, a self-update from a local server); see its header. To try the first launch with an unreleased Kibo Core, start the
app's binary (`Kibo.app/Contents/MacOS/kibo-app`) with `KIBO_INSTALL_FROM` set to a wheel or a clone of this repo.

- **Option+Space** brings Kibo to the front from any app.
- In Core, «Elegir…» opens the macOS folder picker.
- Links in answers open in your browser.
- Quitting the app saves the chat and frees the model the app loaded; one the terminal is using keeps running.
- If it does not start, the reason is shown and logged in `~/Library/Logs/Kibo/serve.log`.

Without the app, `kibo serve` prints one JSON line (`{"port", "token", "version", "pid"}`); open
`http://127.0.0.1:<port>/?t=<token>` in a browser. The token moves out of the address bar on load.

What the interface has:

- **Buscar (⌘K):** one box for pages, projects, chats (archived ones too) and the notes of your vault and your project
  folders. What is not there goes to a new chat as a question, written but not sent. `privado/` is never searched.
- **Hoy**, before you write: who can work right now, where you left each project, and the proposals waiting for you.
- **Proyectos:** every project with its next step and what git has halfway (files without a commit, commits not pushed).
  «Retomar» asks where it was left. The name opens its page: the note, its chats, and «Trabajar en la carpeta» (a Core
  session), «Finder» and «Terminal».
- **IAs:** the local models, Apple Intelligence, OpenCode and the external AIs: what each is for, whether it can
  answer now (and how much memory is missing), and today's use.
- **Chat:** answers written as the model thinks them, with who gave them, time, sources and feedback; photos and files
  attached («+») or dragged in; dictation that writes while you speak; `/` opens the command menu; Parar stops a turn
  and keeps what was written. The model starts loading with your first letter, not when you press Enter.
- **Each chat's «⋯» menu:** Renombrar, Archivar (archived chats move to «Archivados», where you can bring them
  back), Guardar en memoria and Eliminar. «Guardar en memoria» (or saying «guarda este chat en memoria») copies the
  conversation to `raw/chats/` once and writes a draft in `wiki/syntheses/` with what was decided and what is pending,
  so «retoma lo de …» in a new chat finds it.
- **Links:** paste a link and, with web search on, Kibo reads that page and cites it. A page it cannot read (no
  answer, not text, needs JavaScript) is said, not invented.
- **Core:** a session on a folder (typed, or picked with «Elegir…» in the app), its file tree, each proposed change as a card with Aplicar, Rechazar
  and Aplicar todos, «Deshacer último cambio» and Plan.
- **Skills and Propuestas:** install or discard the skills Kibo proposes, add your own (by hand or with
  Kibo), and approve or reject proposals with an optional note.
- **Ajustes:** Automático, Claro or Oscuro; web search on or off; read aloud; show how Kibo decides; the installed
  version with «Buscar actualizaciones»; and the space your chats use, with «Borrar todos».
- **Updates:** when a newer release is out (checked at start and every 6 hours, never in a development copy), a
  banner says so. «Actualizar» in Kibo.app downloads the signed app update, restarts, and brings Kibo Core to the
  same version; in a browser it installs Kibo Core from the release.

It listens only on `127.0.0.1`. Every `/api/*` route and the `/api/events` WebSocket need the token, sent as
`Authorization: Bearer <token>` or `?t=<token>`. Chats are saved in your vault under `.kibo/chats/`.
Photos you attach are understood on this Mac by the same Qwen3.5 model, served by `mlx_vlm.server`. They are
shrunk to 1024 px on the longest side and never sent out.

Working on the interface (React + TypeScript + Vite in `kibo/app/web/`; its look is described in
[docs/design-system.md](docs/design-system.md)):

```bash
uv run kibo serve                                 # note its port and token
cd kibo/app/web && npm ci
KIBO_API=http://127.0.0.1:<port> npm run dev      # then open the Vite URL with ?t=<token>
npm test && npm run build                         # the built dist/ is committed; CI checks it matches
```

## Platforms (roadmap)

Today Kibo runs on macOS with Apple Silicon. Builds for **Windows and Linux** are planned. The platform-specific
parts already sit behind small seams:

| Part | macOS (today) | Windows / Linux (planned) |
|---|---|---|
| Local models | MLX (`mlx_lm.server`; `mlx_vlm.server` for photos) | llama.cpp `llama-server` with GGUF models (already works on macOS) |
| Semantic search | EmbeddingGemma on MLX | the same model as GGUF, or sentence-transformers |
| On-device assistant | Apple Intelligence (Neural Engine) | not available: the small local model takes its place |
| Dictation | macOS's recognizer (`SpeechTranscriber`), WhisperKit as a fallback | whisper.cpp / faster-whisper |
| Voice | Piper | Piper |
| Nightly close | launchd | Task Scheduler / systemd timer |
| RAM detection, clipboard, photo resizing | sysctl, pbcopy, sips | psutil, clip.exe / wl-copy / xclip, Pillow |
| Fine-tuning (LoRA) | MLX | later |

## License

[Apache-2.0](LICENSE).
