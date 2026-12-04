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


def test_review_asks_the_sink_and_applies(tmp_path, rec_sink):
    st = edits.Staging(core.Workspace(tmp_path.resolve()))
    edits.write_file(st, "si.md", "sí")
    assert edits.review(st) == ["+si.md"]
    assert (tmp_path / "si.md").read_text().strip() == "sí"
    assert [c[0] for c in rec_sink.calls if c[0] in ("panel", "ask")] == ["panel", "ask"]
