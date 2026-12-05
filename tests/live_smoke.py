"""Replay of real chat sessions with the real models and the internet; Claude is simulated (no tokens) and
nothing is written to the vault. Run before handing a change over:

    uv run python tests/live_smoke.py            # in the sample folder (tests/sample.py)
    uv run python tests/live_smoke.py ~          # plain chat, no folder (the folder steps are skipped)
    uv run python tests/live_smoke.py <folder>   # any folder with similar Django exercise statements

Each step states what must happen; the script prints PASS/FAIL per step.
"""

from __future__ import annotations

import os
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def main(folder: str) -> int:
    os.chdir(folder)
    from kibo import __main__ as chat
    from kibo import agent, core, delegate, executors, ui

    seen: dict = {}
    agent.log = lambda *a, **k: None                       # keep the owner's action log clean
    delegate.file_result = lambda *a, **k: "wiki/syntheses/(simulado).md"
    real_answer, real_core = ui.answer, core.answer_one

    def answer(text, model, *a, **k):
        seen.setdefault("answers", []).append((model, k.get("extra", ""), text))
        return real_answer(text, model, *a, **k)

    def core_answer(text, session, forced=None):
        seen["core"] = True
        return real_core(text, session, forced)

    def run_executor(ex, brief, web=True):
        seen["brief"] = brief.text
        return "(respuesta simulada de Claude)", executors.Usage(100, 50, 0.0, "simulado", 1.0, 0, True)

    ui.answer, core.answer_one, delegate.run_executor = answer, core_answer, run_executor
    session = agent.Session(folder=core.here())

    def WEB():
        return "🌐" in seen["answers"][-1][1]
    steps = [
        ("cual es la ultima novedad de antrhopic", lambda: "🌐" in seen["answers"][-1][1] or seen.get("warned"),
         "busca en internet (o avisa de que no pudo)"),
        ("est info de donde la has sacado?", lambda: not seen.get("core"), "no salta a la carpeta"),
        ("Cuéntame de qué trata el ejercicio 2 de Django.", lambda: seen.get("core"), "lee la carpeta"),
        ("Quiero que analices el archivo de ejercicio 1 de Django y dsp le pidas a claude que resuelva el primer "
         "apartado en un prompt bien optimizado",
         lambda: "brief" in seen and "FILES" in seen["brief"] and "vino" in seen["brief"].lower(),
         "se lo envía a Claude con el enunciado leído en local"),
        ("Pero que se lo madnes a claude directamente y me de la respuesta",
         lambda: "brief" in seen and "PREVIOUS CONVERSATION" in seen["brief"], "lo envía con la conversación"),
        ("¿cuáles son los mejores coches a día de hoy?", lambda: "🌐" in seen["answers"][-1][1], "busca en internet"),
        ("Hablame de algo interesante de OpenAI", lambda: True, "(contexto para la siguiente)"),
        ("hablame de cosas mas recientes", lambda: "openai" in seen.get("query", "").lower(),
         "busca novedades de OpenAI, no «cosas recientes»"),
        ("pidele a claude una recomendacion de un juego indie, que sea en una unica linea y la puntuacion sobre 5",
         lambda: "brief" in seen and "FILES" not in seen["brief"], "se lo envía a Claude sin la carpeta"),
        ("Quiero que primero tu analices el ejercicio 1 de Django, y dsp le pidas a Claude que resuelva el primer "
         "apartado a partir de tu propuesta sobre el ejercicio",
         lambda: "brief" in seen and "KIBO'S ANALYSIS" in seen["brief"] and "vino" in seen["brief"].lower(),
         "analiza en local y se lo envía a Claude con su análisis y el enunciado"),
        # 2026-12-03 evening: none of these searched (keywords missed them; «busca en internet» became a proposal)
        ("Cuéntame algo interesante que haya sucedido en la actualidad sobre inteligencia artificial.", WEB, "busca"),
        ("Tell me something interesting about OpenAI in the recent week.", WEB, "busca"),
        ("Search on internet something interesting about OpenAI in the recent week, please.", WEB, "busca"),
        ("¿Quién es el entrenador del Barça?", WEB, "busca (sin palabras clave: lo entiende el modelo de Apple)"),
        # only the first sentence: «Mourinho sustituyó a Ancelotti» later on is right (2026-12-05)
        ("¿y el del Madrid?", lambda: WEB() and "ancelotti" not in seen["answers"][-1][2].lower().split(".")[0],
         "sigue buscando, con la pregunta completa (antes buscó «el del Madrid» y dijo Ancelotti)"),
        ("explícame qué es un LLM", lambda: "🌐" not in seen["answers"][-1][1], "no busca lo que no hace falta"),
    ]
    if session.folder is None:  # plain chat (no folder): skip the steps about the Django folder
        steps = [st for st in steps if "carpeta" not in st[2] and "enunciado" not in st[2]]
    from kibo import web
    real_context = web.context

    def context(*a, **k):
        ctx = real_context(*a, **k)
        seen["query"] = ctx.query if ctx else ""
        return ctx
    web.context = context
    real_warn = ui.warn
    ui.warn = lambda msg: (seen.__setitem__("warned", "internet" in msg), real_warn(msg))[1]
    fails = 0
    for q, check, what in steps:
        for k in ("core", "brief", "warned", "query"):
            seen.pop(k, None)
        print(f"\n› {q}")
        chat.handle(q, session, None)
        fake = any(ui.FAKE_DELEGATION.search(t) for m, _, t in seen.get("answers", [])[-1:] if m not in executors.EXECUTORS)
        ok = bool(check()) and not fake
        fails += not ok
        print(f"\n  {'PASS' if ok else 'FAIL'}: {what}" + ("  (¡fingió enviar a otra IA!)" if fake else ""))
    print(f"\n{len(steps) - fails}/{len(steps)} pasos bien")
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main(sys.argv[1]))
    sys.path.insert(0, str(Path(__file__).parent))
    from sample import make
    sys.exit(main(str(make(Path(tempfile.mkdtemp(prefix="kibo-sample-"))))))
