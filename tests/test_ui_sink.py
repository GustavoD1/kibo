"""ui.set_sink: another front end receives what the terminal would print; the terminal itself is unchanged."""

from kibo import core, edits, ui


def test_without_sink_terminal_prints(capsys_console):
    ui.set_sink(None)
    ui.info("hola")
    ui.panel("-x\n+y", "f.py", "diff")
    ui.say("  [dim]c[/]")
    ui.say("texto", "dim", (1, 4))
    out = capsys_console.getvalue()
    assert "hola" in out and "f.py" in out and "+y" in out and "c" in out and "    texto" in out


def test_sink_receives_calls_and_terminal_stays_silent(capsys_console, rec_sink):
    ui.info("a")
    ui.warn("b")
    ui.panel("-x\n+y", "f.py", "diff")
    ui.say("c")
    with ui.thinking("Pensando…"):
        pass
    ui.answer("texto", "diario", 1.5, urls=["https://e.com"])
    assert [c[0] for c in rec_sink.calls if c[0] != "check_cancel"] == [
        "info", "warn", "panel", "say", "thinking", "answer"]
    assert capsys_console.getvalue() == ""


def test_thinking_checks_cancel_on_enter_and_exit(rec_sink):
    with ui.thinking("x"):
        rec_sink.calls.append(("inside", (), {}))
    assert [c[0] for c in rec_sink.calls] == ["check_cancel", "thinking", "inside", "check_cancel"]


def test_interactive_true_with_sink(rec_sink):
    assert ui.interactive() is True


def test_review_asks_the_sink_and_applies(tmp_path, capsys_console, rec_sink):
    st = edits.Staging(core.Workspace(tmp_path.resolve()))
    edits.write_file(st, "si.md", "sí")
    assert edits.review(st) == ["+si.md"]
    assert (tmp_path / "si.md").read_text().strip() == "sí"
    assert [c[0] for c in rec_sink.calls if c[0] in ("panel", "ask")] == ["panel", "ask"]


def _render(fn):
    """What `fn(console)` draws on a 100-column truecolor console, escape codes included."""
    import io
    from rich.console import Console
    buf = io.StringIO()
    con = Console(file=buf, width=100, force_terminal=True, color_system="truecolor", highlight=False)
    fn(con)
    return buf.getvalue()


def _new(capsys_console, call):
    from rich.console import Console
    ui.console = Console(file=capsys_console, width=100, force_terminal=True, color_system="truecolor",
                         highlight=False)
    call()
    return capsys_console.getvalue()


def test_terminal_output_is_identical_to_before_the_sink(capsys_console):
    from rich.syntax import Syntax
    P, T, A = ui.Padding, ui.Text, ui.ACCENT
    cases = [
        ("dim panel with title and subtitle",
         lambda c: c.print(ui.Panel(T("uno\ndos", style="dim"), title="[bold]T[/] [dim]· x[/]",
                                    subtitle="[dim]sub[/]", border_style=A, padding=(1, 2))),
         lambda: ui.panel("uno\ndos", "[bold]T[/] [dim]· x[/]", "dim", subtitle="[dim]sub[/]")),
        ("text panel",
         lambda c: c.print(ui.Panel(T("uno"), title="[bold]T[/]", subtitle="[dim]s[/]", border_style=A,
                                    padding=(1, 2))),
         lambda: ui.panel("uno", "[bold]T[/]", subtitle="[dim]s[/]")),
        ("diff panel",
         lambda c: c.print(ui.Panel(Syntax("-a\n+b", "diff", theme="ansi_dark", word_wrap=True), title="f.py",
                                    title_align="left", border_style="dim", padding=(0, 1))),
         lambda: ui.panel("-a\n+b", "f.py", "diff")),
        ("say with style and pad", lambda c: c.print(P(T("hola", style="dim"), (1, 4))),
         lambda: ui.say("hola", "dim", (1, 4))),
        ("say with pad only", lambda c: c.print(P(T("hola"), (1, 2))), lambda: ui.say("hola", pad=(1, 2))),
        ("say markup", lambda c: c.print("  [dim]x[/]"), lambda: ui.say("  [dim]x[/]")),
        ("say empty", lambda c: c.print(), lambda: ui.say("")),
    ]
    for name, old, new in cases:
        capsys_console.seek(0)
        capsys_console.truncate()
        assert _new(capsys_console, new) == _render(old), name


def test_every_ask_with_letters_passes_options():
    import ast
    import pathlib
    for f in ["kibo/edits.py", "kibo/__main__.py"]:
        for node in ast.walk(ast.parse(pathlib.Path(f).read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "ask":
                src = ast.unparse(node)
                if " = " in src:  # «s = sí · n = no»: lettered questions
                    assert "options=" in src, src


def test_sink_receives_panel_subtitle_and_ask_options(rec_sink):
    ui.panel("x", "t", "text", "sub")
    ui.ask("¿q?  s = sí", "s", options=[("s", "Sí")])
    assert rec_sink.calls[-2] == ("panel", ("x", "t", "text", "sub"), {})
    assert rec_sink.calls[-1] == ("ask", ("¿q?  s = sí", "s", [("s", "Sí")]), {})
