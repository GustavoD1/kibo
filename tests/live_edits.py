"""Live check of phase 2 with the real local model, in a COPY of a folder (never the original). The user's
«sí» is simulated; prints what was proposed and written. Run before handing edits over:

    uv run python tests/live_edits.py            # on the sample folder (tests/sample.py)
    uv run python tests/live_edits.py <folder>   # on a copy of any folder with similar Django exercises
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("HF_HUB_OFFLINE", "1")


def main(src: str) -> int:
    work = Path(tempfile.mkdtemp(prefix="kibo-edits-")) / Path(src).resolve().name
    shutil.copytree(src, work, ignore=shutil.ignore_patterns(".kibo", ".git"))
    existing = {p.name for p in work.glob("*.docx")}
    (work / "saludo.py").write_text("def saludo(nombre):\n    return f'Hola, {nombre}'\n")
    os.chdir(work)
    from kibo import __main__ as chat
    from kibo import agent, core, edits, ui
    (work / "charlas").mkdir(exist_ok=True)  # 2026-12-04: it guessed the root path, heard «no existe» and gave up
    (work / "charlas" / "Presentacion_Criptografia.pptx").write_bytes(edits.pptx_bytes([{"title": "Cripto"}]))
    agent.log = lambda *a, **k: None
    sys.stdin.isatty = lambda: True
    ui.ask = lambda q, d="", options=None: (print(f"  ? {q} → s"), "s")[1]
    session = agent.Session(folder=core.here())
    steps = [
        ("en saludo.py cambia el saludo para que diga Buenos días en vez de Hola",
         lambda: "Buenos días" in (work / "saludo.py").read_text()),
        ("hazme un excel vinos.xlsx con 3 vinos inventados (nombre, precio) y una fila Total con la fórmula de la suma",
         lambda: (work / "vinos.xlsx").exists() and "=SUM" in _xlsx(work / "vinos.xlsx").upper()),
        ("escríbeme un resumen del ejercicio 2 de Django en un word llamado resumen.docx",
         lambda: (work / "resumen.docx").exists() and len(core.doc_lines(work / "resumen.docx")) > 3),
        ("haz una presentación charla.pptx de 3 diapositivas sobre el ejercicio 1 de Django",
         lambda: (work / "charla.pptx").exists()),
        ("ahora pasa ese resumen a PDF, resumen.pdf", lambda: (work / "resumen.pdf").exists()),
        # a Word «a secas» must be blank; then deleting it must work (it said «aún no existe»)
        ("creame un documento word", lambda: _blank_new_docx(work, seen, existing)),
        ("Elimina ese doumento que acabas de crear", lambda: seen and not any(p.exists() for p in seen)),
        ("borrame la presentacion sobre criptografia",
         lambda: not (work / "charlas" / "Presentacion_Criptografia.pptx").exists()),
    ]
    seen: list[Path] = []
    fails = 0
    for q, check in steps:
        print(f"\n› {q}")
        chat.handle(q, session, None)
        ok = bool(check())
        fails += not ok
        print(f"\n  {'PASS' if ok else 'FAIL'}")
    print(f"\n/deshacer → {edits.undo(core.Workspace(work.resolve()))}")
    print(f"\n{len(steps) - fails}/{len(steps)} pasos bien · copia en {work}")
    return 1 if fails else 0


def _blank_new_docx(work: Path, seen: list, existing: set) -> bool:
    from kibo import core
    new = [p for p in work.glob("*.docx") if p.name not in existing | {"resumen.docx"}]
    seen[:] = new
    lines = [ln for p in new for ln in core.doc_lines(p) if ln.strip()]
    print(f"  nuevo(s): {[p.name for p in new]} · {len(lines)} línea(s) de texto")
    return len(new) == 1 and not lines


def _xlsx(p: Path) -> str:
    from openpyxl import load_workbook
    return " ".join(str(c.value) for ws in load_workbook(p).worksheets for row in ws.iter_rows() for c in row)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(main(sys.argv[1]))
    sys.path.insert(0, str(Path(__file__).parent))
    from sample import make
    sys.exit(main(str(make(Path(tempfile.mkdtemp(prefix="kibo-sample-"))))))
