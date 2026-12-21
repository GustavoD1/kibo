"""Kibo Core, phase 2: create and edit files in the open folder, never without the owner's yes.

The model's write tools only *stage* a change. After the answer, Kibo shows each one (a coloured diff for text,
the extracted text for Word, Excel, PowerPoint and PDF) and asks: s = yes · n = no · t = yes to all.
Every applied change leaves a copy in <folder>/.kibo/backups/<time>/ plus a manifest, so /deshacer puts the
folder back, even after closing Kibo. Same jail as reading: nothing outside the folder, no secret files, never
.git/ or .kibo/. Deleting is a change like any other: shown, asked, and the file goes to the backup first, so
/deshacer brings it back. Moving or renaming is a pair of changes (the new file and the old one deleted), so it
gets the same yes, backup and /deshacer. No running commands (yet).

Formats: any text or code file; .docx and .pdf from simple Markdown (# headings, - and 1. lists, | tables |,
**bold**, *italic*, `code`); .xlsx from rows (cells starting with = are formulas); .pptx from slides.
Existing .docx/.pptx/.xlsx can have text replaced, .xlsx cells set, and .docx/text files appended to.
"""

from __future__ import annotations

import difflib
import io
import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .core import DOC_TYPES, Refused, Workspace, doc_lines

PROTECTED_DIRS = {".git", ".kibo"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".ico", ".zip", ".gz", ".tar", ".7z", ".rar",
              ".mp3", ".mp4", ".mov", ".wav", ".m4a", ".exe", ".dll", ".so", ".dylib", ".bin", ".class", ".jar",
              ".pyc", ".o", ".a", ".woff", ".woff2", ".ttf", ".otf", ".psd", ".key", ".numbers", ".pages", ".doc",
              ".xls", ".ppt"}
MAX_WRITE = 5_000_000
MAX_DELETE = 100_000_000   # the backup copy is kept in .kibo/backups/
PREVIEW_LINES = 120


@dataclass
class Change:
    rel: str
    new: bytes | None          # None: delete the file
    old: bytes | None          # None: the file does not exist yet
    folder: int | None = None  # deleting a whole folder: how many files it holds

    @property
    def created(self) -> bool:
        return self.old is None and self.folder is None

    @property
    def deleted(self) -> bool:
        return self.new is None


@dataclass
class Staging:
    """Changes proposed during one answer, waiting for the owner's yes."""
    ws: Workspace
    changes: dict[str, Change] = field(default_factory=dict)
    web: bool = False                     # written from web results: their [n] marks stay out of documents
    flat: bool = False                    # the app chat's files: loose files, no folders (the download needs it)

    def target(self, rel: str, literal: bool = False) -> Path:
        p = self.ws.resolve(rel, literal)  # jail, privado/ and secret files, as for reading
        parts = p.relative_to(self.ws.root).parts
        if not parts or any(x in PROTECTED_DIRS for x in parts):
            raise Refused(f"{rel}: no escribo ahí")
        if p.is_dir():
            raise Refused(f"{rel}: es una carpeta; dame la ruta de un archivo")
        if self.flat and len(parts) > 1:  # 2026-12-07: skill-x/SKILL.md could not be downloaded from the chat
            raise Refused(f"{rel}: en el chat los archivos van sueltos, sin carpetas; usa solo un nombre de archivo "
                          "que diga qué es")
        return p

    def current(self, rel: str) -> bytes | None:
        """The file as it would be after the changes already proposed (several edits to one file chain)."""
        p = self.target(rel)
        key = self.ws.rel(p)
        if key in self.changes:
            return self.changes[key].new
        return p.read_bytes() if p.exists() else None

    def stage(self, rel: str, new: bytes, literal: bool = False) -> str:
        """literal: a real path (OpenCode's), not one a model wrote."""
        if len(new) > MAX_WRITE:
            raise Refused(f"{rel}: demasiado grande para escribirlo")
        p = self.target(rel, literal)
        key = self.ws.rel(p)
        if key in self.changes:
            self.changes[key].new = new
        else:
            self.changes[key] = Change(key, new, p.read_bytes() if p.exists() else None)
        ch = self.changes[key]
        if ch.old == ch.new:
            del self.changes[key]
            return f"{key}: sin cambios (el contenido ya era ese)"
        return (f"PROPUESTO ({'crear' if ch.created else 'editar'} {key}). Aún no está escrito: Kibo se lo enseña "
                "al owner al terminar tu respuesta y lo aplica si dice que sí.")

    def missing(self, rel: str) -> Refused:
        """«no existe», plus where a file with that name does exist: the model guessed the path and gave up."""
        name = Path(rel.replace("\\", "/")).name
        hits = [self.ws.rel(p) for p in self.ws.walk(self.ws.root) if p.name.lower() == name.lower()][:5]
        return Refused(f"{rel}: no existe" + (f"; con ese nombre hay: {', '.join(hits)} (usa esa ruta)" if hits else ""))

    def delete(self, rel: str, literal: bool = False) -> str:
        p = self.ws.resolve(rel, literal)
        if p.is_dir():
            return self.delete_folder(p, rel)
        p = self.target(rel, literal)
        key = self.ws.rel(p)
        if key in self.changes and self.changes[key].created:  # proposed in this same answer: just withdraw it
            del self.changes[key]
            return f"{key}: lo retiro de lo propuesto (aún no existía)"
        if not p.exists():
            raise self.missing(rel)
        if p.stat().st_size > MAX_DELETE:
            raise Refused(f"{rel}: demasiado grande para borrarlo guardando copia; que lo borre el owner")
        self.changes[key] = Change(key, None, p.read_bytes())
        return (f"PROPUESTO (borrar {key}). Aún no está borrado: Kibo se lo enseña al owner al terminar tu respuesta, "
                "guarda una copia y lo borra solo si dice que sí.")

    def delete_folder(self, p: Path, rel: str) -> str:
        parts = p.relative_to(self.ws.root).parts
        if not parts or any(x in PROTECTED_DIRS for x in parts):
            raise Refused(f"{rel}: no borro esa carpeta")
        files = [f for f in p.rglob("*") if f.is_file()]
        if sum(f.stat().st_size for f in files) > MAX_DELETE:
            raise Refused(f"{rel}: demasiado grande para borrarla guardando copia; que la borre el owner")
        key = self.ws.rel(p)
        self.changes[key] = Change(key, None, None, folder=len(files))
        return (f"PROPUESTO (borrar la carpeta {key}/ con {len(files)} archivos). Aún no está borrada: Kibo se lo "
                "enseña al owner al terminar tu respuesta, guarda una copia y la borra solo si dice que sí.")

    def clear(self) -> None:
        self.changes.clear()


def delete_file(st: Staging, path: str) -> str:
    return st.delete(path)


def move_file(st: Staging, path: str, new_path: str) -> str:
    """Rename or move: stage the copy, then the deletion of the original (both shown, both undone together)."""
    data = st.current(path)
    if data is None:
        raise st.missing(path)
    if st.target(new_path).exists():
        raise Refused(f"{new_path}: ya existe; elige otro nombre")
    st.stage(new_path, data)
    st.delete(path)
    return (f"PROPUESTO (mover {st.ws.rel(st.target(path))} → {st.ws.rel(st.target(new_path))}). Aún no está hecho: "
            "Kibo se lo enseña al owner al terminar tu respuesta y lo hace si dice que sí.")


# --- text and code ------------------------------------------------------------------------------------------------
def _is_text_path(p: Path) -> bool:
    return p.suffix.lower() not in DOC_TYPES and p.suffix.lower() not in BINARY_EXT


def _decode(data: bytes, rel: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{rel}: no es un archivo de texto UTF-8") from None


def write_file(st: Staging, path: str, content: str) -> str:
    p = st.target(path)
    if not _is_text_path(p):
        raise Refused(f"{path}: para {p.suffix} usa create_document, create_spreadsheet o create_presentation")
    if content and not content.endswith("\n"):
        content += "\n"
    return st.stage(path, content.encode("utf-8"))


def _strip_numbers(text: str) -> str:
    """read_file shows «  12│ code»: models sometimes copy the numbers into old_text."""
    return re.sub(r"(?m)^\s*\d+\s*[│|]\s?", "", text)


def edit_file(st: Staging, path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
    p = st.target(path)
    if not _is_text_path(p):
        raise Refused(f"{path}: es un documento; usa edit_document")
    cur = st.current(path)
    if cur is None:
        raise Refused(f"{path}: no existe; para crearlo usa write_file")
    text = _decode(cur, path)
    n = text.count(old_text)
    if n == 0 and old_text.strip():
        alt = _strip_numbers(old_text)
        if alt != old_text and text.count(alt) >= 1:
            old_text, n = alt, text.count(alt)
            new_text = _strip_numbers(new_text)
    if n == 0:
        raise Refused(f"no encuentro ese texto en {path}. Vuelve a leerlo con read_file y copia el fragmento "
                      "exacto, sin los números de línea")
    if n > 1 and not replace_all:
        raise Refused(f"ese texto aparece {n} veces en {path}: incluye más líneas alrededor para que sea único, "
                      "o usa replace_all=true")
    text = text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1)
    return st.stage(path, text.encode("utf-8"))


# --- Markdown → blocks (for Word and PDF) ---------------------------------------------------------------------
def md_blocks(md: str) -> list[tuple[str, object, int]]:
    """(kind, content, level): heading, bullet, number, table (rows), code, para, rule."""
    out: list[tuple[str, object, int]] = []
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.lstrip().startswith("```"):
            code, i = [], i + 1
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(("code", "\n".join(code), 0))
            i += 1
            continue
        if m := re.match(r"^(#{1,6})\s+(.*)", ln):
            out.append(("heading", m.group(2).strip(), len(m.group(1))))
        elif re.match(r"^\s*([-*_])\s*\1\s*\1[\s\1]*$", ln):
            out.append(("rule", "", 0))
        elif ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            out.append(("table", rows, 0))
            continue
        elif m := re.match(r"^(\s*)[-*+•]\s+(.*)", ln):
            out.append(("bullet", m.group(2), len(m.group(1)) // 2))
        elif m := re.match(r"^(\s*)\d+[.)]\s+(.*)", ln):
            out.append(("number", m.group(2), len(m.group(1)) // 2))
        else:
            para = [ln.strip()]
            while (i + 1 < len(lines) and lines[i + 1].strip()
                   and not re.match(r"^\s*(#|[-*+•]\s|\d+[.)]\s|\||```)", lines[i + 1])):
                i += 1
                para.append(lines[i].strip())
            out.append(("para", " ".join(para), 0))
        i += 1
    return out


INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)")


def _runs(text: str) -> list[tuple[str, str]]:
    """«a **b** *c* `d`» → [("a ", ""), ("b", "b"), (" ", ""), ("c", "i"), …]"""
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            out.append((part[2:-2], "b"))
        elif part.startswith("`") and part.endswith("`"):
            out.append((part[1:-1], "c"))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append((part[1:-1], "i"))
        else:
            out.append((part, ""))
    return out


def _docx_add(d, md: str) -> None:
    from docx.shared import Pt
    for kind, content, level in md_blocks(md):
        if kind == "heading":
            d.add_heading(str(content), level=min(level, 4) if level > 1 or d.paragraphs else 0)
            continue
        if kind == "rule":
            d.add_paragraph("―" * 20)
            continue
        if kind == "table":
            rows = [r for r in content if r]  # type: ignore[union-attr]
            if not rows:
                continue
            width = max(len(r) for r in rows)
            t = d.add_table(rows=len(rows), cols=width)
            t.style = "Table Grid"
            for r, row in enumerate(rows):
                for c in range(width):
                    cell = t.cell(r, c)
                    cell.text = ""
                    for txt, style in _runs(row[c] if c < len(row) else ""):
                        run = cell.paragraphs[0].add_run(txt)
                        run.bold = style == "b" or r == 0
                        run.italic = style == "i"
            continue
        if kind == "code":
            p = d.add_paragraph()
            run = p.add_run(str(content))
            run.font.name = "Courier New"
            run.font.size = Pt(9)
            continue
        style = {"bullet": "List Bullet", "number": "List Number"}.get(kind)
        if style and level:
            style += f" {min(level + 1, 3)}"
        p = d.add_paragraph(style=style) if style else d.add_paragraph()
        for txt, st in _runs(str(content)):
            run = p.add_run(txt)
            run.bold, run.italic = st == "b", st == "i"
            if st == "c":
                run.font.name = "Courier New"


def docx_bytes(md: str, base: bytes | None = None) -> bytes:
    import docx
    d = docx.Document(io.BytesIO(base)) if base else docx.Document()
    _docx_add(d, md)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


FONT_SETS = [  # (regular, bold, italic): macOS, Windows, Linux; the first one present is used
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
     "/System/Library/Fonts/Supplemental/Arial Italic.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/ariali.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/TTF/DejaVuSans-Oblique.ttf"),
]


def pdf_bytes(md: str, title: str = "") -> bytes:
    from fpdf import FPDF
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 18)
    pdf.set_margins(20, 18, 20)
    fonts = next((f for f in FONT_SETS if all(os.path.exists(x) for x in f)), None)
    font = fonts[0] if fonts else None
    if fonts:
        for style, path in zip(("", "B", "I"), fonts):
            pdf.add_font("kibo", style, path)
        family = "kibo"
    else:  # core font: Latin-1 only
        family = "helvetica"
    if title:
        pdf.set_title(title)
    pdf.add_page()

    def clean(s: str) -> str:
        return s if font else s.encode("latin-1", "replace").decode("latin-1")

    def md_inline(s: str) -> str:  # fpdf2's markdown: **bold**, __italic__
        s = re.sub(r"(?<!\*)\*([^*\s][^*]*)\*(?!\*)", r"__\1__", s)
        return clean(s.replace("`", ""))

    w = pdf.epw
    number = 0
    for kind, content, level in md_blocks(md):
        number = number + 1 if kind == "number" else 0
        if kind == "heading":
            size = {1: 20, 2: 16, 3: 13}.get(level, 12)
            pdf.set_font(family, "B", size)
            pdf.ln(2)
            pdf.multi_cell(w, size * 0.5, clean(str(content)), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif kind == "rule":
            pdf.line(pdf.l_margin, pdf.get_y() + 2, pdf.l_margin + w, pdf.get_y() + 2)
            pdf.ln(5)
        elif kind == "table":
            rows = [r for r in content if r]  # type: ignore[union-attr]
            if rows:
                pdf.set_font(family, "", 10)
                width = max(len(r) for r in rows)
                with pdf.table(col_widths=[1] * width, text_align="LEFT") as t:
                    for row in rows:
                        r = t.row()
                        for c in range(width):
                            r.cell(clean(row[c] if c < len(row) else "").replace("**", ""))
                pdf.ln(2)
        elif kind == "code":
            pdf.set_font("courier", "", 9)
            pdf.multi_cell(w, 4.5, clean(str(content)).encode("latin-1", "replace").decode("latin-1"),
                           new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        else:
            pdf.set_font(family, "", 11)
            indent = 6 * (level + (kind != "para"))
            lead = {"bullet": "• " if font else "- ", "number": f"{number}. "}.get(kind, "")
            pdf.set_x(pdf.l_margin + indent)
            pdf.multi_cell(w - indent, 5.5, lead + md_inline(str(content)), markdown=True, align="L",
                           new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1 if kind != "para" else 2)
    return bytes(pdf.output())


PLACEHOLDER = re.compile(r"^(nuevo |new )?(documento|document|word|archivo|file)( nuevo| en blanco| vac[ií]o| sin "
                         r"t[ií]tulo| blank| untitled)?$|\b(en blanco|blank|vac[ií]o|empty|a petici[oó]n del owner)\b",
                         re.I)


def is_placeholder(content: str) -> bool:
    """«# Nuevo Documento / Este es un documento en blanco…»: what Gemma writes when asked for a blank Word
    (live run 2026-12-03, even when told to pass ""). A document whose only text says it is blank is blank."""
    lines = [re.sub(r"^[#>*\-\s]+|[*_`]", "", ln).strip(" .") for ln in content.splitlines()]
    lines = [ln for ln in lines if ln and not re.fullmatch(r'(content\s*[:=]?\s*)?(""|\'\')', ln)]
    if not lines:  # «content ""»: Gemma copied the instruction itself (live run 2026-12-04)
        return bool(content.strip())
    return len(lines) <= 3 and all(PLACEHOLDER.search(ln) for ln in lines)


def create_document(st: Staging, path: str, content: str) -> str:
    if is_placeholder(content):
        content = ""
    if st.web:  # Gemma copies the search's [3] into the document even when told not to (2026-12-05)
        content = re.sub(r"[ \t]?\[\d+(?:\s*,\s*\d+)*\]", "", content)
    p = st.target(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return st.stage(path, docx_bytes(content))
    if ext == ".pdf":
        return st.stage(path, pdf_bytes(content, p.stem))
    if _is_text_path(p):
        return write_file(st, path, content)
    raise Refused(f"{path}: create_document hace .docx y .pdf (y texto); para {ext} usa create_spreadsheet o "
                  "create_presentation")


# --- Excel -------------------------------------------------------------------------------------------------------
def _cell_value(v):
    if isinstance(v, str):
        s = v.strip()
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        if re.fullmatch(r"-?\d+[.,]\d+", s):
            return float(s.replace(",", "."))
    return v


def xlsx_bytes(sheets: dict[str, list[list]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in (sheets or {"Hoja1": []}).items():
        ws = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", "", str(name))[:31] or "Hoja")
        for row in rows or []:
            ws.append([_cell_value(v) for v in (row if isinstance(row, list) else [row])])
        for c in ws[1] if ws.max_row >= 1 and rows else []:
            c.font = Font(bold=True)
        for i, col in enumerate(ws.iter_cols(values_only=True), 1):
            width = max((len(str(v)) for v in col if v is not None), default=8)
            ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), 60)
        if rows:
            ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def create_spreadsheet(st: Staging, path: str, sheets: dict[str, list[list]]) -> str:
    p = st.target(path)
    if p.suffix.lower() == ".csv":
        import csv
        buf = io.StringIO()
        csv.writer(buf).writerows(next(iter(sheets.values()), []) if sheets else [])
        return st.stage(path, buf.getvalue().encode("utf-8"))
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        raise Refused(f"{path}: create_spreadsheet hace .xlsx o .csv")
    return st.stage(path, xlsx_bytes(sheets))


def set_cells(st: Staging, path: str, cells: dict[str, object], sheet: str = "") -> str:
    from openpyxl import load_workbook
    cur = st.current(path)
    if cur is None:
        raise Refused(f"{path}: no existe; créalo con create_spreadsheet")
    if st.target(path).suffix.lower() not in (".xlsx", ".xlsm"):
        raise Refused(f"{path}: set_cells es para .xlsx")
    wb = load_workbook(io.BytesIO(cur))
    if sheet and sheet not in wb.sheetnames:
        wb.create_sheet(sheet[:31])
    ws = wb[sheet] if sheet else wb.active
    for ref, v in cells.items():
        if not re.fullmatch(r"[A-Za-z]{1,3}\d{1,7}", ref.strip()):
            raise Refused(f"{ref}: referencia de celda no válida (usa p. ej. B7)")
        ws[ref.strip().upper()] = _cell_value(v)
    buf = io.BytesIO()
    wb.save(buf)
    return st.stage(path, buf.getvalue())


# --- PowerPoint --------------------------------------------------------------------------------------------------
def pptx_bytes(slides: list[dict], base: bytes | None = None) -> bytes:
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation(io.BytesIO(base)) if base else Presentation()
    for i, s in enumerate(slides or []):
        title = str(s.get("title", "")).strip()
        bullets = [str(b) for b in s.get("bullets", []) or []]
        layout = prs.slide_layouts[0 if i == 0 and not base and not bullets else 1]
        slide = prs.slides.add_slide(layout)
        if slide.shapes.title is not None:
            slide.shapes.title.text = title
        body = next((ph for ph in slide.placeholders if ph.placeholder_format.idx == 1), None)
        if body is not None:
            tf = body.text_frame
            tf.clear()
            for j, b in enumerate(bullets or ([str(s.get("subtitle", ""))] if s.get("subtitle") else [])):
                para = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                level = (len(b) - len(b.lstrip(" "))) // 2
                para.text = b.strip().lstrip("-•* ").strip()
                para.level = min(level, 4)
                if len(bullets) > 7:
                    para.font.size = Pt(16)
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(s["notes"])
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def create_presentation(st: Staging, path: str, slides: list[dict]) -> str:
    if st.target(path).suffix.lower() != ".pptx":
        raise Refused(f"{path}: create_presentation hace .pptx")
    return st.stage(path, pptx_bytes(slides))


# --- edit existing documents ---------------------------------------------------------------------------------------
def _replace_in_paragraph(par, old: str, new: str) -> int:
    """Replace inside one python-docx/python-pptx paragraph. Keeps the formatting of the run where the match
    starts; runs spanning the match are merged into it."""
    full = "".join(r.text for r in par.runs)
    n = full.count(old)
    if not n:
        return 0
    single = [r for r in par.runs if old in r.text]
    if single:
        for r in single:
            r.text = r.text.replace(old, new)
        return n
    start = full.index(old)
    pos, first = 0, None
    for r in par.runs:
        end = pos + len(r.text)
        if first is None and end > start:
            first = r
        pos = end
    first.text = full.replace(old, new)
    for r in par.runs:
        if r is not first:
            r.text = ""
    return n


def edit_document(st: Staging, path: str, old_text: str, new_text: str) -> str:
    p = st.target(path)
    ext = p.suffix.lower()
    cur = st.current(path)
    if cur is None:
        raise st.missing(path)
    n = 0
    buf = io.BytesIO()
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(cur))
        pars = list(d.paragraphs) + [par for t in d.tables for row in t.rows for c in row.cells for par in c.paragraphs]
        for sec in d.sections:
            pars += list(sec.header.paragraphs) + list(sec.footer.paragraphs)
        n = sum(_replace_in_paragraph(par, old_text, new_text) for par in pars)
        d.save(buf)
    elif ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(io.BytesIO(cur))
        for slide in prs.slides:
            for shape in slide.shapes:
                frames = [shape.text_frame] if shape.has_text_frame else []
                if getattr(shape, "has_table", False) and shape.has_table:
                    frames += [c.text_frame for row in shape.table.rows for c in row.cells]
                for tf in frames:
                    n += sum(_replace_in_paragraph(par, old_text, new_text) for par in tf.paragraphs)
            if slide.has_notes_slide:
                n += sum(_replace_in_paragraph(par, old_text, new_text)
                         for par in slide.notes_slide.notes_text_frame.paragraphs)
        prs.save(buf)
    elif ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(cur))
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and old_text in c.value:
                        n += c.value.count(old_text)
                        c.value = _cell_value(c.value.replace(old_text, new_text)) if c.value.strip() == old_text \
                            else c.value.replace(old_text, new_text)
        wb.save(buf)
    elif ext == ".pdf":
        raise Refused("los PDF no se pueden editar por dentro: puedo crear uno nuevo con create_document")
    else:
        return edit_file(st, path, old_text, new_text)
    if not n:
        raise Refused(f"no encuentro «{old_text[:60]}» en {path}. Léelo con read_file y copia el texto exacto")
    return st.stage(path, buf.getvalue())


def append_to_document(st: Staging, path: str, content: str) -> str:
    p = st.target(path)
    cur = st.current(path)
    if p.suffix.lower() == ".docx":
        return st.stage(path, docx_bytes(content, cur))
    if p.suffix.lower() == ".pptx":
        raise Refused("para añadir diapositivas usa create_presentation con las que quieras añadir")
    if not _is_text_path(p):
        raise Refused(f"{path}: append_to_document es para .docx y archivos de texto")
    text = _decode(cur, path) if cur else ""
    if text and not text.endswith("\n"):
        text += "\n"
    return st.stage(path, (text + content.rstrip("\n") + "\n").encode("utf-8"))


# --- preview ---------------------------------------------------------------------------------------------------
def _text_lines(rel: str, data: bytes | None) -> list[str]:
    if data is None:
        return []
    p = Path(rel)
    if p.suffix.lower() in DOC_TYPES:  # a unique fake path: doc_lines caches by (path, size)
        return doc_lines(Path("/kibo-preview") / uuid.uuid4().hex / p.name, data)
    return data.decode("utf-8", errors="replace").splitlines()


def summary(ch: Change) -> str:
    """One line for a new document's card; its text stays behind «Ver vista previa» (owner, 2026-12-05)."""
    if not ch.created or ch.deleted or Path(ch.rel).suffix.lower() not in DOC_TYPES | {".md", ".csv", ".txt"}:
        return ""
    words = sum(len(ln.split()) for ln in _text_lines(ch.rel, ch.new))
    return f"Documento nuevo · {words} palabras" if words else "Documento nuevo, en blanco"


def preview(ch: Change) -> str:
    if ch.deleted:  # name and size only: the owner knows the file by its name (2026-12-04)
        what = (f"{ch.folder} archivo{'s' if ch.folder != 1 else ''}" if ch.folder is not None
                else f"{len(ch.old or b'') / 1024:.0f} KB")
        return f"se borra; queda una copia en .kibo/backups y /deshacer lo recupera · {what}"
    old, new = _text_lines(ch.rel, ch.old), _text_lines(ch.rel, ch.new)
    if ch.created:
        body = [f"+{ln}" for ln in new] or ["(en blanco)"]
    else:
        body = [ln for ln in difflib.unified_diff(old, new, ch.rel, ch.rel, n=2, lineterm="")][2:]
        if not body:
            body = ["(mismo texto; cambia el formato o los datos internos)"]
    if len(body) > PREVIEW_LINES:
        body = body[:PREVIEW_LINES] + [f"… {len(body) - PREVIEW_LINES} líneas más"]
    return "\n".join(body)


# --- apply / undo ------------------------------------------------------------------------------------------------
def _kibo_dir(root: Path) -> Path:
    d = root / ".kibo"
    if not d.exists():
        d.mkdir()
        (d / ".gitignore").write_text("*\n")  # Kibo's backups never end up in the owner's git
    return d


def _atomic_write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.kibo-tmp")
    tmp.write_bytes(data)
    if p.exists():
        shutil.copymode(p, tmp)
    os.replace(tmp, p)


def apply(ws: Workspace, changes: list[Change]) -> Path:
    """Write the changes; the previous versions go to .kibo/backups/<time>/ with a manifest for /deshacer."""
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{uuid.uuid4().hex[:4]}"
    bdir = _kibo_dir(ws.root) / "backups" / stamp
    bdir.mkdir(parents=True)
    manifest = []
    for ch in changes:
        p = ws.resolve(ch.rel, literal=True)
        if ch.folder is not None:
            shutil.copytree(p, bdir / ch.rel, dirs_exist_ok=True)
            shutil.rmtree(p)
            manifest.append({"path": ch.rel, "created": False, "deleted": True, "folder": True})
            continue
        if ch.old is not None:
            (bdir / ch.rel).parent.mkdir(parents=True, exist_ok=True)
            (bdir / ch.rel).write_bytes(p.read_bytes() if p.exists() else ch.old)
        manifest.append({"path": ch.rel, "created": ch.created, "deleted": ch.deleted})
        if ch.deleted:
            p.unlink(missing_ok=True)
        else:
            _atomic_write(p, ch.new)
    (bdir / "kibo-manifest.json").write_text(json.dumps({"changes": manifest, "undone": False}, ensure_ascii=False))
    return bdir


def last_batch(root: Path) -> Path | None:
    base = root / ".kibo" / "backups"
    if not base.is_dir():
        return None
    for d in sorted(base.iterdir(), reverse=True):
        m = d / "kibo-manifest.json"
        if m.exists() and not json.loads(m.read_text()).get("undone"):
            return d
    return None


def undo(ws: Workspace) -> list[str]:
    """Put back the last applied batch. Created files are moved into the backup folder, not deleted."""
    bdir = last_batch(ws.root)
    if bdir is None:
        return []
    m = json.loads((bdir / "kibo-manifest.json").read_text())
    done = []
    for item in m["changes"]:
        p = ws.resolve(item["path"], literal=True)
        if item.get("folder"):
            shutil.copytree(bdir / item["path"], p, dirs_exist_ok=True)
            done.append(f"+{item['path']}")
        elif item["created"]:
            if p.exists():
                dest = bdir / "deshecho" / item["path"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), dest)
            done.append(f"-{item['path']}")
        else:
            _atomic_write(p, (bdir / item["path"]).read_bytes())
            done.append(f"{'+' if item.get('deleted') else '~'}{item['path']}")
    m["undone"] = True
    (bdir / "kibo-manifest.json").write_text(json.dumps(m, ensure_ascii=False))
    return done


def title(ws: Workspace, ch: Change) -> str:
    if ch.deleted:
        return f"🗑 borrar {'la carpeta ' if ch.folder is not None else ''}{ch.rel}{'/' if ch.folder is not None else ''}"
    t = f"✎ {'nuevo' if ch.created else 'cambio en'} {ch.rel}"
    parent = Path(ch.rel).parent
    while parent != Path(".") and not (ws.root / parent.parent).exists():
        parent = parent.parent
    if parent != Path(".") and not (ws.root / parent).exists():
        t += f"  (carpeta nueva: {parent.as_posix()}/)"
    return t


def review(st: Staging) -> list[str]:
    """Show each proposed change and ask. Returns «+ruta» / «~ruta» / «-ruta» for what was written or deleted."""
    from . import ui
    if not st.changes:
        return []
    changes = list(st.changes.values())
    st.clear()
    if not ui.interactive():
        ui.warn(f"He preparado {len(changes)} cambio(s) en archivos, pero escribirlos necesita tu «sí» en el chat "
                "(kibo, sin argumentos). No he tocado nada.")
        return []
    yes, all_yes = [], False
    for ch in changes:
        ui.panel(preview(ch), title(st.ws, ch), "diff", summary(ch))
        if all_yes:
            yes.append(ch)
            continue
        verb = "Lo borro" if ch.deleted else "Lo creo" if ch.created else "Aplico el cambio"
        a = ui.ask(f"¿{verb}?  s = sí · n = no" + (" · t = sí a todos" if len(changes) > 1 else ""), "n",
                   options=[("s", "Sí"), ("n", "No"), *([("t", "Sí a todos")] if len(changes) > 1 else [])])
        if a in ("t", "todos"):
            all_yes = True
        if a in ("s", "si", "sí", "y", "yes", "t", "todos"):
            yes.append(ch)
        else:
            ui.info(f"No toco {ch.rel}.")
    still = []
    for ch in yes:  # the answer can take a while: never write over what changed meanwhile
        # shortcut: a folder to delete is not compared; hash its files if that ever bites
        try:
            now = st.ws.resolve(ch.rel, literal=True).read_bytes() if ch.folder is None else ch.old
        except FileNotFoundError:
            now = None
        except OSError:  # a folder now, or not readable
            now = False
        if now != ch.old:
            ui.warn(f"{ch.rel} ha cambiado desde que preparé la propuesta: no lo piso. Pídemelo otra vez.")
        else:
            still.append(ch)
    yes = still
    if not yes:
        return []
    try:
        apply(st.ws, yes)
    except Exception as exc:  # noqa: BLE001
        ui.error(f"No he podido escribir: {exc}")
        return []
    done = [("-" if ch.deleted else "+" if ch.created else "~") + ch.rel for ch in yes]
    ui.ok(f"Hecho: {', '.join(('borrado ' if d[0] == '-' else '') + d[1:] for d in done)}.  /deshacer lo revierte.")
    return done
