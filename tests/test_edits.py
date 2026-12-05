"""Kibo Core phase 2: files are created and edited only after the owner's yes, can be undone, stay in the jail."""

import sys

import pytest

from kibo import core, edits


@pytest.fixture
def st(tmp_path):
    (tmp_path / "app.py").write_text("def hola():\n    return 'hola'\n\n\ndef adios():\n    return 'adios'\n")
    return edits.Staging(core.Workspace(tmp_path.resolve()))


def _text(st, rel):
    return "\n".join(edits._text_lines(rel, st.changes[rel].new))


def test_text_edit_is_only_proposed_until_applied_and_can_be_undone(st):
    root = st.ws.root
    out = edits.edit_file(st, "app.py", "return 'hola'", "return 'hola, mundo'")
    assert out.startswith("PROPUESTO") and "'hola'\n" in (root / "app.py").read_text()   # not written yet
    edits.write_file(st, "notas/nuevo.md", "# Nuevo")
    edits.apply(st.ws, list(st.changes.values()))
    assert "hola, mundo" in (root / "app.py").read_text() and (root / "notas/nuevo.md").exists()
    assert (root / ".kibo" / ".gitignore").read_text() == "*\n"
    assert sorted(edits.undo(st.ws)) == ["-notas/nuevo.md", "~app.py"]
    assert "hola, mundo" not in (root / "app.py").read_text() and not (root / "notas/nuevo.md").exists()
    assert edits.undo(st.ws) == []


def test_edit_file_needs_a_unique_exact_match(st):
    with pytest.raises(core.Refused, match="no encuentro"):
        edits.edit_file(st, "app.py", "return 'hello'", "x")
    with pytest.raises(core.Refused, match="2 veces"):
        edits.edit_file(st, "app.py", "    return", "    yield")
    edits.edit_file(st, "app.py", "    return", "    yield", replace_all=True)
    assert _text(st, "app.py").count("yield") == 2


def test_line_numbers_copied_from_read_file_are_ignored(st):
    edits.edit_file(st, "app.py", "     2│     return 'hola'", "     2│     return 'hi'")
    assert "return 'hi'" in _text(st, "app.py")


def test_edits_to_one_file_chain(st):
    edits.edit_file(st, "app.py", "'hola'", "'uno'")
    edits.edit_file(st, "app.py", "'adios'", "'dos'")
    assert "'uno'" in _text(st, "app.py") and "'dos'" in _text(st, "app.py") and len(st.changes) == 1


@pytest.mark.parametrize("bad", ["../fuera.txt", "/etc/hosts", ".env", ".git/config", ".kibo/x", "."])
def test_writes_stay_in_the_jail(st, bad):
    (st.ws.root / ".git").mkdir(exist_ok=True)
    with pytest.raises(core.Refused):
        edits.write_file(st, bad, "x")


def test_word_from_markdown_then_edited(st):
    md = "# Informe de vinos\n\nIntro con **negrita** y *cursiva*.\n\n- uno\n- dos\n\n| País | Vinos |\n|---|---|\n| España | 3 |"
    edits.create_document(st, "informe.docx", md)
    text = _text(st, "informe.docx")
    assert "Informe de vinos" in text and "negrita" in text and "España" in text
    edits.apply(st.ws, list(st.changes.values()))
    st.clear()
    edits.edit_document(st, "informe.docx", "España", "Portugal")
    edits.append_to_document(st, "informe.docx", "## Conclusión\n\nFin.")
    text = _text(st, "informe.docx")
    assert "Portugal" in text and "España" not in text and "Conclusión" in text
    assert "Portugal" in edits.preview(st.changes["informe.docx"])


def test_pdf_keeps_accents(st):
    edits.create_document(st, "carta.pdf", "# Café y canción\n\nUn párrafo con **ñ** y acentos: árbol.\n\n- punto")
    assert "Café y canción" in _text(st, "carta.pdf") and "árbol" in _text(st, "carta.pdf")


def test_excel_with_formulas_and_cells(st):
    edits.create_spreadsheet(st, "gastos.xlsx", {"Mayo": [["Concepto", "Euros"], ["Luz", "40,5"], ["Agua", 20],
                                                          ["Total", "=SUM(B2:B3)"]]})
    from openpyxl import load_workbook
    import io
    wb = load_workbook(io.BytesIO(st.changes["gastos.xlsx"].new))
    assert wb["Mayo"]["B2"].value == 40.5 and wb["Mayo"]["B4"].value == "=SUM(B2:B3)"
    assert "Total | =SUM(B2:B3)" in _text(st, "gastos.xlsx")   # the preview showed an empty Total
    edits.set_cells(st, "gastos.xlsx", {"A5": "Gas", "b5": 12})
    wb = load_workbook(io.BytesIO(st.changes["gastos.xlsx"].new))
    assert wb["Mayo"]["B5"].value == 12
    edits.create_spreadsheet(st, "gastos.csv", {"x": [["a", "b"], [1, 2]]})
    assert st.changes["gastos.csv"].new.decode().splitlines() == ["a,b", "1,2"]


def test_powerpoint(st):
    edits.create_presentation(st, "charla.pptx", [{"title": "Django"}, {"title": "Modelos",
                                                  "bullets": ["Vino", "  Precio"], "notes": "decir algo"}])
    text = _text(st, "charla.pptx")
    assert "Modelos" in text and "Vino" in text
    edits.apply(st.ws, list(st.changes.values()))
    st.clear()
    edits.edit_document(st, "charla.pptx", "Vino", "Uva")
    assert "Uva" in _text(st, "charla.pptx")


def test_wrong_tool_for_the_format(st):
    with pytest.raises(core.Refused, match="create_document"):
        edits.write_file(st, "a.docx", "x")
    with pytest.raises(core.Refused):
        edits.edit_document(st, "a.pdf", "x", "y")


def test_review_without_a_terminal_writes_nothing(st, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    edits.write_file(st, "x.md", "hola")
    assert edits.review(st) == [] and not (st.ws.root / "x.md").exists() and not st.changes


def test_review_asks_each_change(st, monkeypatch):
    from kibo import ui
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    answers = iter(["s", "n"])
    monkeypatch.setattr(ui, "ask", lambda *a, **k: next(answers))
    edits.write_file(st, "si.md", "sí")
    edits.write_file(st, "no.md", "no")
    assert edits.review(st) == ["+si.md"]
    assert (st.ws.root / "si.md").exists() and not (st.ws.root / "no.md").exists()


@pytest.mark.parametrize("q", ["hazme un excel con los gastos del mes", "escríbeme un resumen del ejercicio 2 en un word",
                               "crea una presentación de 5 diapositivas sobre Django", "pásalo a PDF"])
def test_file_requests_go_to_the_folder(django, q):
    assert core.about_folder(q, django)


def test_core_agent_has_the_write_tools(django):
    from kibo.config import PROFILES, DEFAULT_PROFILE
    a = django.folder.agent_for(PROFILES[DEFAULT_PROFILE])
    names = set(a._function_toolset.tools)
    assert {"write_file", "edit_file", "create_document", "create_spreadsheet", "create_presentation",
            "edit_document", "set_cells", "append_to_document", "read_file", "move_file"} <= names


def test_spreadsheet_tool_has_no_free_text_keys(django):
    """Gemma wrote {Mercado de Coches:[…]} for a dict keyed by sheet name; mlx-lm failed to parse it (2026-12-03)."""
    import json
    from kibo.config import PROFILES, DEFAULT_PROFILE
    tool = django.folder.agent_for(PROFILES[DEFAULT_PROFILE])._function_toolset.tools["create_spreadsheet"]
    assert "additionalProperties\": {" not in json.dumps(tool.tool_def.parameters_json_schema)
    django.folder.staging.clear()
    out = tool.function("coches.xlsx", [{"name": "Mercado de Coches", "rows": [["Marca", "Precio"], ["Seat", 20000]]}])
    assert out.startswith("PROPUESTO") and "Seat" in "".join(edits._text_lines("coches.xlsx",
                                                                                django.folder.staging.changes["coches.xlsx"].new))


@pytest.mark.parametrize("q, yes", [
    ("en saludo.py cambia el saludo para que diga Buenos días", True), ("hazme un excel con los gastos", True),
    ("crea un archivo notas.md con la lista", True), ("¿qué hace saludo.py?", False),
    ("explícame el ejercicio 2", False),
])
def test_wants_write(q, yes):
    assert core.wants_write(q) == yes


# --- «Elimina ese doumento que acabas de crear» → «aún no ha sido creado, no puedo borrarlo» ---
def test_delete_is_proposed_backed_up_and_undone(st):
    root = st.ws.root
    out = edits.delete_file(st, "app.py")
    assert out.startswith("PROPUESTO") and (root / "app.py").exists()        # nothing happens without the yes
    ch = st.changes["app.py"]
    assert ch.deleted and not ch.created and "def hola" not in edits.preview(ch)  # name and size only
    edits.apply(st.ws, [ch])
    assert not (root / "app.py").exists()
    assert edits.undo(st.ws) == ["+app.py"] and "def hola" in (root / "app.py").read_text()


def test_delete_refuses_missing_files_and_the_jail(st):
    for bad in ["no-existe.txt", "../fuera.txt", ".kibo/x"]:
        with pytest.raises(core.Refused):
            edits.delete_file(st, bad)


def test_deleting_a_file_proposed_in_the_same_answer_just_withdraws_it(st):
    edits.write_file(st, "nuevo.md", "x")
    assert "retiro" in edits.delete_file(st, "nuevo.md") and not st.changes


def test_review_asks_before_deleting(st, monkeypatch):
    from kibo import ui
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    asked = []
    monkeypatch.setattr(ui, "ask", lambda q, *a, **k: (asked.append(q), "s")[1])
    edits.delete_file(st, "app.py")
    assert edits.review(st) == ["-app.py"] and "borro" in asked[0] and not (st.ws.root / "app.py").exists()


def test_blank_document_preview_says_so(st):
    edits.create_document(st, "Documento.docx", "")
    assert "en blanco" in edits.preview(st.changes["Documento.docx"])


def test_core_agent_can_delete(django):
    from kibo.config import PROFILES, DEFAULT_PROFILE
    a = django.folder.agent_for(PROFILES[DEFAULT_PROFILE])
    assert "delete_file" in a._function_toolset.tools and "delete_file" in core.WRITE_TOOLS


def test_after_review_the_model_knows_what_was_written():
    """Next turn the model is told «ya está hecho» instead of believing the file is only proposed."""
    note = core.outcome_note(["+Documento.docx"], ["otro.md"], "/Users/x/Práctica AII")
    assert "ya está hecho" in note and "Documento.docx" in note and "otro.md" in note
    # 2026-12-05: asked «¿dónde se ha guardado?», Gemma read the note as a complaint about a missing proposal
    assert "/Users/x/Práctica AII" in note and "no la escribe el owner" in note
    assert core.outcome_note([], [], "/x") == ""


def test_the_model_cannot_announce_the_owners_yes():
    """Live run 2026-12-03: Gemma copied the note and wrote «[Kibo: el owner dijo sí…]» before he answered."""
    out = "He propuesto Documento.docx.\n\n[Kibo: el owner dijo sí y ya está hecho de verdad: Documento.docx (creado).]"
    assert core.KIBO_NOTE.sub("\n\n", out).strip() == "He propuesto Documento.docx."
    assert "Kibo" in core.KIBO_NOTE.sub("", "Kibo Core lee la carpeta.")


@pytest.mark.parametrize("q", ["Elimina ese doumento que acabas de crear", "bórralo", "delete that file"])
def test_delete_requests_after_a_write_go_to_the_folder_and_need_a_tool(django, q):
    django.folder.last_written = ["Informe_Ejemplo.docx"]
    assert core.about_folder(q, django) and core.wants_write(q, django.folder)


def test_blank_document_rule_is_in_the_instructions():
    assert "en blanco" in core.INSTRUCTIONS.lower() and "delete_file" in core.INSTRUCTIONS


@pytest.mark.parametrize("content, blank", [
    ("# Nuevo Documento\nEste es un documento en blanco creado a petición del owner.", True),
    ("# Nuevo Documento\nEste es un documento en blanco creado según tu petición.", True),
    ("", True), ("# Documento", True), ('content ""', True), ('""', True),  # 2026-12-04: the instruction, copied
    ("# Informe\nEl documento resume las ventas.", False), ("# Lista de la compra\n- leche\n- pan", False),
])
def test_a_blank_word_is_really_blank(content, blank):
    assert edits.is_placeholder(content) == blank or (content == "" and blank)


@pytest.mark.parametrize("said, shown", [
    ("He creado un documento en blanco llamado Documento.docx.", "Propongo crear un documento en blanco llamado Documento.docx."),
    ("Ya he eliminado el archivo.", "Propongo eliminar el archivo."),
    ("He propuesto la eliminación de Documento.docx.", "He propuesto la eliminación de Documento.docx."),
])
def test_no_he_creado_before_the_owners_yes(said, shown):
    assert core.as_proposal(said) == shown


# --- 2026-12-03 night (a Documents folder) -----------------------------------------------------------------------
@pytest.fixture
def documents(tmp_path):
    root = tmp_path / "Documents"
    root.mkdir()
    (root / "Informe_Ejemplo.docx").write_bytes(edits.docx_bytes("# Informe"))
    return edits.Staging(core.Workspace(root.resolve()))


def test_folder_name_as_prefix_means_the_folder_itself(documents):
    """It wrote «Documents/New_Document.docx» and created ~/Documents/Documents/; then could not find a file."""
    edits.create_document(documents, "Documents/New_Document.docx", "")
    assert list(documents.changes) == ["New_Document.docx"]
    assert "Informe_Ejemplo.docx" in documents.ws.find_files("Informe_Ejemplo.docx", "Documents")


def test_a_real_subfolder_with_the_same_name_is_kept(tmp_path):
    (tmp_path / "kibo" / "kibo").mkdir(parents=True)
    ws = core.Workspace((tmp_path / "kibo").resolve())
    assert ws.resolve("kibo/x.py") == ws.root / "kibo" / "x.py"


def test_rename_is_a_move_with_yes_and_undo(documents):
    """«change the title of the last document … document 1»: it created a new file instead of renaming."""
    root = documents.ws.root
    out = edits.move_file(documents, "Informe_Ejemplo.docx", "document 1.docx")
    assert "PROPUESTO" in out and (root / "Informe_Ejemplo.docx").exists()
    edits.apply(documents.ws, list(documents.changes.values()))
    assert (root / "document 1.docx").exists() and not (root / "Informe_Ejemplo.docx").exists()
    edits.undo(documents.ws)
    assert (root / "Informe_Ejemplo.docx").exists() and not (root / "document 1.docx").exists()
    with pytest.raises(core.Refused):
        edits.move_file(documents, "no-existe.docx", "x.docx")


def test_a_new_folder_is_named_in_the_preview_title(documents):
    edits.create_document(documents, "Presentaciones/charla.docx", "")
    ch = documents.changes["Presentaciones/charla.docx"]
    assert "carpeta nueva: Presentaciones/" in edits.title(documents.ws, ch)
    edits.create_document(documents, "otro.docx", "")
    assert "carpeta nueva" not in edits.title(documents.ws, documents.changes["otro.docx"])


# --- deleting -----------------------------------------------------------------------------------
def test_delete_preview_is_the_name_and_size_not_the_content(documents):
    """«no me gusta que salga ese preview de lo que hay dentro»: big files would flood the screen."""
    edits.delete_file(documents, "Informe_Ejemplo.docx")
    text = edits.preview(documents.changes["Informe_Ejemplo.docx"])
    assert "KB" in text and "Informe" not in text.split("·")[-1] and len(text.splitlines()) == 1


def test_delete_a_folder_with_yes_and_undo(documents):
    """«borrame la carpeta prueba1» (an empty folder) and the Documents/ that Kibo itself created by mistake."""
    root = documents.ws.root
    (root / "prueba1").mkdir()
    (root / "Documents" / "sub").mkdir(parents=True)
    (root / "Documents" / "Presentacion.pptx").write_bytes(b"x" * 10)
    for name in ("prueba1", "Documents"):
        assert "PROPUESTO" in edits.delete_file(documents, name)
    assert "carpeta" in edits.title(documents.ws, documents.changes["Documents"])
    assert "1 archivo" in edits.preview(documents.changes["Documents"])
    edits.apply(documents.ws, list(documents.changes.values()))
    assert not (root / "prueba1").exists() and not (root / "Documents").exists()
    assert (root / "Informe_Ejemplo.docx").exists()
    assert sorted(edits.undo(documents.ws)) == ["+Documents", "+prueba1"]
    assert (root / "Documents" / "Presentacion.pptx").read_bytes() == b"x" * 10 and (root / "prueba1").is_dir()
    assert (root / "Documents" / "sub").is_dir()


@pytest.mark.parametrize("bad", [".", "", "../", ".kibo", ".git"])
def test_the_open_folder_itself_is_never_deleted(documents, bad):
    (documents.ws.root / ".git").mkdir(exist_ok=True)
    with pytest.raises(core.Refused):
        edits.delete_file(documents, bad)


def test_a_missing_path_points_to_the_file_with_that_name(documents):
    """«borrame la presentacion» tried Presentacion.pptx at the root, heard «no existe» and gave up,
    though it was in the subfolder Documents/."""
    (documents.ws.root / "Documents").mkdir()
    (documents.ws.root / "Documents" / "Presentacion.pptx").write_bytes(b"x")
    for op in (lambda: edits.delete_file(documents, "Presentacion.pptx"),
               lambda: edits.move_file(documents, "Presentacion.pptx", "otra.pptx")):
        with pytest.raises(core.Refused, match="Documents/Presentacion.pptx"):
            op()
    with pytest.raises(core.Refused, match=r"no existe$"):
        edits.delete_file(documents, "nada.pptx")
