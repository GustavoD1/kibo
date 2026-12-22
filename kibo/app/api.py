"""Local REST + WebSocket API for the desktop app. Listens on 127.0.0.1 only; every /api route needs the token."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from .. import config, core, delegate, executors, memory, npu, projects, skills, ui, worker
from .. import version as kibo_version
from .. import server as model_server
from ..planner import TOOL_DESC
from . import chats, find, library, update
from .runner import Busy, Runner

WEB = Path(__file__).parent / "web"
MAX_UPLOAD = 50 * 1024 * 1024
DOWNLOADS = Path.home() / "Downloads"


class NewChat(BaseModel):
    mode: str
    folder: str | None = None


class ChatPatch(BaseModel):
    title: str | None = None
    archived: bool | None = None


class SkillSwitch(BaseModel):
    active: bool


class SkillText(BaseModel):
    text: str
    filename: str = ""


class OpenProject(BaseModel):
    where: str


class Message(BaseModel):
    text: str
    files: list[str] = []


class Feedback(BaseModel):
    sentiment: str
    text: str = ""
    index: int | None = None  # position of the Kibo message in chat.messages


class Settings(BaseModel):
    model: str | None = None
    speak: bool | None = None
    details: bool | None = None
    web: bool | None = None


class Speak(BaseModel):
    index: int | None = None  # position of the Kibo message in chat.messages; None stops reading


class Upgrade(BaseModel):
    version: str


class Answer(BaseModel):
    id: str
    value: str


class Warm(BaseModel):
    chat: str = ""


class Voice(BaseModel):
    chat: str


class Decide(BaseModel):
    file: str
    decision: str
    note: str = ""


class CandidateDecide(BaseModel):
    file: str
    name: str
    decision: str
    note: str = ""


def _editable() -> bool:
    """True when kibo is installed in editable mode: pip/uv write direct_url.json with dir_info.editable."""
    try:
        raw = importlib.metadata.distribution("kibo").read_text("direct_url.json")
        return bool(raw and json.loads(raw).get("dir_info", {}).get("editable"))
    except importlib.metadata.PackageNotFoundError:
        return False


def _ver(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


SAVE_AS = ["on run argv", 'tell application "System Events"', "activate",
           'set f to choose file name with prompt "¿Dónde guardo el documento?" default name (item 1 of argv) '
           "default location (path to downloads folder)", "end tell", "return POSIX path of f", "end run"]


def ask_save_path(name: str) -> Path | None:
    """The Mac's «Guardar como» (it asks itself before replacing a file). None = cancelled; OSError = no dialog."""
    if sys.platform != "darwin":
        raise OSError("sin diálogo")
    cmd = ["osascript", *[a for line in SAVE_AS for a in ("-e", line)], name]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip())
    if "-128" in r.stderr:  # «Cancelar»
        return None
    raise OSError(r.stderr.strip() or "osascript falló")


def git_state(folder: Path) -> dict | None:
    """Branch, changed or untracked files and commits not pushed; None if git fails or takes too long."""
    cmd = ["git", "-c", "core.fsmonitor=false", "-C", str(folder), "status", "--porcelain=v2", "--branch"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=5,
                           env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    lines = r.stdout.splitlines()
    head = dict(line[2:].split(" ", 1) for line in lines if line.startswith("# "))
    ab = head.get("branch.ab")  # absent without an upstream
    return {"branch": head.get("branch.head", ""), "changed": sum(not line.startswith("# ") for line in lines),
            "unpushed": int(ab.split()[0]) if ab else None}


def project_folder(p: projects.Project) -> Path | None:
    ok = p.folder and p.folder.is_dir() and not projects._private_path(p.folder)
    return p.folder if ok else None


def create_app(token: str, runner: Runner | None = None) -> FastAPI:
    queues: set[asyncio.Queue] = set()
    loop_box: list[asyncio.AbstractEventLoop] = []

    @asynccontextmanager
    async def lifespan(_):
        loop_box[:] = [asyncio.get_running_loop()]
        yield
        # uvicorn re-raises SIGTERM after a graceful exit, so cleanup must happen here, not after server.run()
        try:
            app.state.runner.stop()
            app.state.runner.join(2)  # let the stopped turn save its chat
        finally:
            model_server.stop_mine_if_idle()  # the terminal may be using the server we started

    recent: deque = deque(maxlen=500)  # replay buffer for clients that reconnect
    seq = [0]
    lock = threading.Lock()

    def emit(ev: dict) -> None:  # called from the runner's worker thread
        with lock:
            seq[0] += 1
            ev = {**ev, "seq": seq[0]}
            if recent and ev["type"] == recent[-1]["type"] and ev["type"] in ("partial", "voice_partial"):
                recent.pop()  # each one carries the whole text: the last is enough for whoever reconnects
            recent.append(ev)
            if loop_box:
                for q in list(queues):
                    loop_box[0].call_soon_threadsafe(q.put_nowait, ev)

    app = FastAPI(title="Kibo", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.emit = emit
    app.state.runner = runner = runner or Runner(emit)

    @app.exception_handler(KeyError)
    async def _404(_, e):
        return JSONResponse({"detail": f"no existe: {e.args[0] if e.args else ''}"}, 404)

    @app.exception_handler(ValueError)
    async def _400(_, e):
        return JSONResponse({"detail": str(e)}, 400)

    @app.exception_handler(Busy)
    async def _409(_, e):
        return JSONResponse({"detail": "Kibo está ocupado con otra respuesta"}, 409)

    def auth(request: Request) -> None:
        got = request.query_params.get("t") or request.headers.get("authorization", "").removeprefix("Bearer ")
        if not secrets.compare_digest(got.encode(), token.encode()):
            raise HTTPException(401, "token no válido")

    api = APIRouter(prefix="/api", dependencies=[Depends(auth)])

    @api.get("/status")
    def status():
        cur = model_server.current()
        model = cur and cur.get("model")
        if model and isinstance(model, str):  # server.json is unvalidated
            prof = next((x for x in config.PROFILES.values() if x.model == model), None)
            cur = {**cur, "label": (prof and prof.label) or model.split("/")[-1]}
        return {"version": kibo_version(), "free_gb": round(memory.available_gb(), 1),
                "loaded": cur, "npu": npu.available(), "dev": _editable(), "running": runner.running()}

    @api.get("/models")
    def models():
        return [{"key": k, "label": v[0], "folder_only": k == "opencode"} for k, v in ui.MODELS.items()]

    @api.get("/team")
    def team():
        cur = model_server.current() or {}
        free = memory.available_gb()
        usable = free + (cur.get("est_gb") or 0.0)  # the loaded model is freed on a switch
        models = []
        for p in config.PROFILES.values():
            missing = max(0.0, p.est_gb + config.SAFETY_GB - usable)
            models.append({"key": p.alias, "role": p.name, "label": p.label, "gb": p.est_gb, "engine": p.engine,
                           "downloaded": model_server.downloaded(p.model), "fits": missing == 0,
                           "missing_gb": math.ceil(missing * 10) / 10, "loaded": cur.get("model") == p.model, "note": p.note,
                           "desc": ui.ROLE_DESC.get(p.name, p.description)})
        external = []
        for e in executors.EXECUTORS.values():
            calls, tokens = delegate.executor_today(e.name)
            external.append({"key": e.name, "label": e.label, "automatic": e.automatic, "available": e.available(),
                             "plan": e.plan, "calls_today": calls, "tokens_today": tokens})
        ok, reason = worker.available()
        code = config.PROFILES.get("code")
        return {"free_gb": round(free, 1), "models": models, "apple": {"available": npu.available()},
                "external": external, "worker": {"key": "opencode", "label": "OpenCode", "available": ok,
                                                 "reason": reason, "model": code.label if code else None}}

    @api.get("/projects")
    def project_list():
        return [{"slug": p.slug, "title": p.title, "status": p.status, "updated": p.updated, "summary": p.summary,
                 "next": p.next, "folder": str(f) if (f := project_folder(p)) else None,
                 "private": p.private, "note": find.note_id(p.path)} for p in projects.load()]

    @api.get("/projects/git")
    def project_git():
        folders = {p.slug: f for p in projects.load()
                   if p.status != "done" and (f := project_folder(p)) and (f / ".git").exists()}
        unique = list(set(folders.values()))
        with ThreadPoolExecutor(max_workers=4) as pool:
            states = dict(zip(unique, pool.map(git_state, unique)))
        return {slug: states[f] for slug, f in folders.items() if states[f]}

    @api.post("/projects/{slug}/open")
    def open_project(slug: str, b: OpenProject):
        if b.where not in ("finder", "terminal"):
            raise ValueError("where: finder o terminal")
        folder = next((project_folder(p) for p in projects.load() if p.slug == slug), None)
        if not folder:
            raise KeyError(slug)
        if sys.platform != "darwin":
            raise ValueError("Abrir carpetas desde Kibo solo funciona en macOS")
        app_args = ["-a", "Terminal"] if b.where == "terminal" else []
        if subprocess.run(["open", *app_args, str(folder)], check=False).returncode:
            raise ValueError("No he podido abrir la carpeta")
        return {"ok": True}

    @api.get("/search")
    def search(q: str = ""):
        return find.search(q)

    @api.get("/note")
    def note(id: str):
        return find.note(id)

    @api.get("/commands")
    def commands(folder: int = 0):
        from ..__main__ import commands_app
        names = skills.slash_names()
        builtin = commands_app(bool(folder), with_skills=False)
        return [{"name": n, "desc": d, "kind": "skill" if n[1:] in names and n not in builtin else "command"}
                for n, d in commands_app(bool(folder)).items()]

    @api.get("/chats")
    def list_chats(mode: str, archived: int = 0):
        return chats.list_chats(mode, bool(archived))

    @api.post("/chats")
    def new_chat(b: NewChat):
        folder = b.folder
        if b.mode == "core":
            if not folder:
                raise HTTPException(400, "Elige una carpeta para el modo Core")
            try:
                folder = str(core.open_folder(folder).root)
            except SystemExit as e:  # open_folder reports bad folders by exiting
                raise HTTPException(400, str(e).strip()) from None
        c = chats.new(b.mode, folder)
        chats.save(c)
        return asdict(c)

    @api.get("/chats-usage")
    def usage():
        return {"bytes": chats.usage_bytes(), "notice_due": chats.notice_due()}

    @api.post("/chats-notice-seen")
    def notice_seen():
        chats.mark_notice_seen()
        return {"ok": True}

    @api.get("/chats/{chat_id}")
    def get_chat(chat_id: str):
        return asdict(chats.load(chat_id))

    @api.patch("/chats/{chat_id}")
    def patch_chat(chat_id: str, b: ChatPatch):
        return asdict(chats.update(chat_id, b.title, b.archived))

    @api.delete("/chats/{chat_id}", status_code=204)
    def delete_chat(chat_id: str):
        runner.forget(chat_id)
        chats.delete(chat_id)
        return Response(status_code=204)

    @api.put("/chats/{chat_id}/files/{name}")
    async def put_file(chat_id: str, name: str, request: Request):
        too_big = HTTPException(413, "el archivo pesa más de 50 MB")
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
            raise too_big
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_UPLOAD:
                raise too_big
        return {"name": await run_in_threadpool(chats.add_file, chat_id, name, bytes(data))}

    @api.get("/chats/{chat_id}/files/{name}")
    def get_file(chat_id: str, name: str):
        return FileResponse(chats.file_path(chat_id, name))

    @api.post("/chats/{chat_id}/files/{name}/download")
    def download_file(chat_id: str, name: str):
        """«Descargar» a document Kibo made in the chat: the Mac's «Guardar como» asks where (the app's web view
        cannot save files itself); without that dialog, a copy in Downloads. Either way it is shown in Finder."""
        src = chats.file_path(chat_id, name)
        try:
            out = ask_save_path(src.name)
        except OSError:
            out = None
            DOWNLOADS.mkdir(parents=True, exist_ok=True)
            out, n = DOWNLOADS / src.name, 1
            while out.exists():  # never overwrite one the owner already has
                out, n = DOWNLOADS / f"{src.stem} ({n}){src.suffix}", n + 1
        if out is None:
            return {"cancelled": True}
        if out.suffix.lower() != src.suffix.lower():  # the owner typed a name without its extension
            out = out.with_name(out.name + src.suffix)
        shutil.copy2(src, out)  # the dialog already asked before replacing an existing file
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", str(out)], check=False)
        return {"path": str(out)}

    @api.post("/chats/{chat_id}/messages")
    def message(chat_id: str, b: Message):
        return {"turn": runner.submit(chat_id, b.text, b.files)}

    @api.post("/chats/{chat_id}/feedback")
    def feedback(chat_id: str, b: Feedback):
        from ..__main__ import record_feedback
        if b.sentiment not in ("bien", "mal", "positive", "negative"):
            raise ValueError("sentiment: bien o mal")
        positive = b.sentiment in ("bien", "positive")
        if not b.text.strip():  # feedback() records nothing without text
            raise ValueError("Dime qué te ha gustado" if positive else "Dime qué cambiar")
        request, chat = None, chats.load(chat_id)
        if b.index is not None:
            msgs = chat.messages
            if not (0 < b.index < len(msgs) and msgs[b.index]["role"] == "kibo" and msgs[b.index - 1]["role"] == "user"):
                raise ValueError("Ese mensaje no es una respuesta de Kibo")
            request = msgs[b.index - 1]["text"]
        ok, msg = record_feedback(b.text, "positive" if positive else "negative", request, chat.private)
        return {"ok": ok, "message": msg}

    @api.post("/chats/{chat_id}/speak")
    def speak(chat_id: str, b: Speak):
        return {"reading": runner.read_aloud(chat_id, b.index)}

    @api.get("/chats/{chat_id}/tree")
    def tree(chat_id: str):
        c = chats.load(chat_id)
        if c.mode != "core" or not c.folder:
            raise ValueError("Solo los chats Core tienen carpeta")
        try:
            ws = core.open_folder(c.folder)
        except SystemExit as e:  # open_folder reports bad folders by exiting
            raise HTTPException(400, str(e).strip()) from None
        return {"root": str(ws.root), "files": [ws.rel(p) for p in ws.walk(ws.root, 2000)]}

    @api.post("/stop")
    def stop():
        runner.stop()
        return {"ok": True}

    @api.post("/answer")
    def answer(b: Answer):
        return {"ok": runner.answer(b.id, b.value)}

    @api.post("/warm")
    def warm(b: Warm):
        runner.warm(b.chat)
        return {"ok": True}

    @api.post("/voice")
    def voice(b: Voice):
        return {"turn": runner.voice(b.chat)}

    @api.post("/voice/finish")
    def voice_finish():
        runner.finish_voice()
        return {"ok": True}

    @api.post("/settings")
    def settings(b: Settings):
        out = runner.settings(b.model, b.speak, b.details)
        if b.web is not None:
            update.write_web(b.web, config.SETTINGS_FILE)
            config.WEB_ANSWERS = b.web  # delegate.web_enabled() reads it at call time
        return {**out, "web": config.WEB_ANSWERS}

    @api.get("/settings")
    def get_settings():
        return {"model": ui.settings["model"], "speak": bool(ui.settings["speak"]),
                "details": bool(ui.settings["details"]), "web": bool(config.WEB_ANSWERS)}

    @api.get("/version")
    def version():
        installed, dev = kibo_version(), _editable()
        out = {"installed": installed, "latest": None, "newer": False, "dev": dev, "error": None}
        try:  # a development copy also compares: it updates with git, but should know a release is ahead
            out["latest"] = update.latest()
            out["newer"] = _ver(out["latest"]) > _ver(installed)
        except (RuntimeError, ValueError) as e:
            out["error"] = str(e)
        return out

    @api.post("/update")
    def upgrade(b: Upgrade):
        if _editable() or not re.fullmatch(r"\d+\.\d+\.\d+", b.version):
            raise HTTPException(400, "versión no válida o instalación de desarrollo")
        cmd = [shutil.which("uv") or "uv", "tool", "install", "--python", "3.13", "--force",
               update.wheel(b.version)]  # the release wheel: no `git` needed (a Mac without Xcode tools has none)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"ok": False, "message": str(e)}
        return {"ok": r.returncode == 0, "message": (r.stdout + r.stderr).strip()[-500:]}

    @api.get("/skills")
    def get_skills():
        return library.list_skills()

    @api.post("/skills")
    def add_skill(draft: dict):
        return {"file": library.add_skill(draft)}

    @api.post("/skills/draft")
    def draft_skill(b: SkillText):
        return library.draft_skill(b.text)

    @api.post("/skills/parse")
    def parse_skill(b: SkillText):
        return library.parse_skill(b.text, b.filename)

    @api.put("/skills/{name}")
    def put_skill(name: str, draft: dict):
        return {"file": library.update_skill(name, draft)}

    @api.patch("/skills/{name}")
    def patch_skill(name: str, b: SkillSwitch):
        library.set_active(name, b.active)
        return {"ok": True}

    @api.delete("/skills/{name}")
    def delete_skill(name: str):
        library.delete_skill(name)
        return {"ok": True}

    @api.get("/tools")
    def tools():
        return [{"name": n, "desc": d} for n, d in TOOL_DESC.items()]

    @api.post("/skills/candidates/decide")
    def decide_candidate(b: CandidateDecide):
        library.decide_candidate(b.file, b.name, b.decision, b.note)
        return {"ok": True}

    @api.get("/proposals")
    def proposals():
        return library.list_proposals()

    @api.post("/proposals/decide")
    def decide(b: Decide):
        library.decide(b.file, b.decision, b.note)
        return {"ok": True}

    app.include_router(api)

    @app.websocket("/api/events")
    async def events(ws: WebSocket):
        got = ws.query_params.get("t") or ws.headers.get("authorization", "").removeprefix("Bearer ")
        if not secrets.compare_digest(got.encode(), token.encode()):
            await ws.accept()  # closing before accept reaches the client as an HTTP 403, not 4401
            await ws.close(code=4401)
            return
        await ws.accept()
        q: asyncio.Queue = asyncio.Queue()
        since = int(v) if (v := ws.query_params.get("since", "")).isdigit() else 0
        with lock:  # replay and live registration are atomic: no gap, no duplicate
            for ev in recent:
                if ev["seq"] > since:
                    q.put_nowait(ev)
            queues.add(q)
        recv = asyncio.ensure_future(ws.receive())
        get = None
        try:
            while True:
                get = asyncio.ensure_future(q.get())
                await asyncio.wait({recv, get}, return_when=asyncio.FIRST_COMPLETED)
                if get.done():
                    await ws.send_json(get.result())
                else:
                    get.cancel()
                if recv.done():
                    if recv.result()["type"] == "websocket.disconnect":
                        break
                    recv = asyncio.ensure_future(ws.receive())  # ignore client messages
        except Exception:  # noqa: BLE001  (client went away)
            pass
        finally:
            recv.cancel()
            if get:
                get.cancel()
            queues.discard(q)

    @app.get("/")
    def index():
        dist = WEB / "dist" / "index.html"
        return FileResponse(dist if dist.exists() else WEB / "index.html")

    if (WEB / "dist").is_dir():
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=WEB / "dist"), name="static")
    return app
