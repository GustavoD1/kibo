import threading

import pytest

from kibo import ui
from kibo.app.sink import AppSink


def wait_events(events, n=1):
    for _ in range(500):
        if len(events) >= n:
            return
        threading.Event().wait(0.01)
    raise AssertionError("no event emitted")


def make():
    events = []
    return AppSink(events.append), events


def test_ask_waits_for_answer_question():
    sink, events = make()
    sink.begin("t1")
    got = []
    t = threading.Thread(target=lambda: got.append(sink.ask("¿Sigo?", "n", [("s", "Sí"), ("n", "No")])))
    t.start()
    wait_events(events)
    q = events[0]
    assert q["type"] == "question" and q["turn"] == "t1" and q["default"] == "n"
    assert q["options"] == [{"key": "s", "label": "Sí"}, {"key": "n", "label": "No"}]
    assert sink.answer_question("zzz", "s") is False
    assert sink.answer_question(q["id"], " S ") is True
    assert sink.answer_question(q["id"], "s") is False
    t.join(timeout=5)
    assert not t.is_alive() and got == ["s"]


def test_ask_empty_value_returns_default():
    sink, events = make()
    got = []
    t = threading.Thread(target=lambda: got.append(sink.ask("?", "n")))
    t.start()
    wait_events(events)
    sink.answer_question(events[0]["id"], "  ")
    t.join(timeout=5)
    assert not t.is_alive() and got == ["n"]


def test_cancel_wakes_ask_with_keyboard_interrupt():
    sink, events = make()
    res = []

    def run():
        try:
            sink.ask("?", "")
        except KeyboardInterrupt:
            res.append("ki")

    t = threading.Thread(target=run)
    t.start()
    wait_events(events)
    sink.cancel()
    t.join(timeout=5)
    assert not t.is_alive() and res == ["ki"]
    with pytest.raises(KeyboardInterrupt):
        sink.check_cancel()
    sink.begin("t2")
    sink.check_cancel()


def test_answer_event_is_cleaned_and_updates_last():
    sink, events = make()
    sink.answer("Va [[wiki/concepts/x|X]] ok", "diario", 1.5, changes=["+a"], extra="e")
    e = events[0]
    assert e["type"] == "answer" and e["turn"] is None
    assert e["model"] == "diario" and e["model_label"] == ui.MODEL_LABEL["diario"]
    assert e["sources"] == ["wiki/concepts/x"] and "[[" not in e["text"]
    assert e["changes"] == ["+a"] and e["seconds"] == 1.5 and e["urls"] == []
    assert ui.last.sources == ["wiki/concepts/x"]


def test_simple_events_strip_markup_but_panel_body_stays_raw():
    sink, events = make()
    sink.begin("t")
    sink.info("[dim]hola[/]")
    sink.step(1, 2, "[bold]x[/]")
    sink.panel("[a]b [x]", "[b]T[/]", "diff", "")
    sink.panel("[x] hecho", "[b]T[/]", "text", "[i]s[/]")
    sink.say("[red]z[/]")
    sink.clear()
    assert [e["type"] for e in events] == ["info", "step", "panel", "panel", "say"]
    assert events[0]["text"] == "hola" and events[1] == {"type": "step", "turn": "t", "i": 1, "n": 2, "text": "x"}
    assert events[2]["body"] == "[a]b [x]" and events[2]["title"] == "T"
    assert events[3]["body"] == "[x] hecho" and events[3]["title"] == "T" and events[3]["subtitle"] == "s"


def test_thinking_updates_and_ends_even_on_error():
    sink, events = make()
    with pytest.raises(ValueError):
        with sink.thinking("a") as st:
            st.update("[dim]b…[/]")
            raise ValueError
    assert [(e["type"], e.get("text")) for e in events] == [
        ("thinking", "a"), ("thinking", "b…"), ("thinking_end", None)]


def test_ask_after_cancel_raises_without_question():
    sink, events = make()
    sink.cancel()
    with pytest.raises(KeyboardInterrupt):
        sink.ask("?", "n")
    assert events == []


def test_cancel_then_begin_before_waiter_wakes_still_raises():
    sink, events = make()
    res = []

    def run():
        try:
            res.append(sink.ask("?", "n"))
        except KeyboardInterrupt:
            res.append("ki")

    t = threading.Thread(target=run)
    t.start()
    wait_events(events)
    sink.cancel()
    sink.begin("t2")
    t.join(timeout=5)
    assert not t.is_alive() and res == ["ki"]


def test_changes_event():
    sink, events = make()
    sink.begin("t1")
    sink.changes(["+a.py", "~b.py"])
    assert events == [{"type": "changes", "turn": "t1", "changes": ["+a.py", "~b.py"]}]


def test_ui_changes_terminal_prints_nothing(capsys_console):
    ui.set_sink(None)
    ui.changes(["+a.py"])
    assert capsys_console.getvalue() == ""


def test_ui_changes_goes_to_sink(rec_sink):
    ui.changes(["+a.py"])
    assert ("changes", (["+a.py"],), {}) in rec_sink.calls
