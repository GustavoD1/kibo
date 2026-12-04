import threading

import pytest

from kibo import ui
from kibo.app.sink import AppSink


def make():
    events = []
    return AppSink(events.append), events


def test_ask_waits_for_answer_question():
    sink, events = make()
    sink.begin("t1")
    got = []
    t = threading.Thread(target=lambda: got.append(sink.ask("¿Sigo?", "n", [("s", "Sí"), ("n", "No")])))
    t.start()
    for _ in range(500):
        if events:
            break
        threading.Event().wait(0.01)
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
    t = threading.Thread(target=lambda: sink.ask("?", "n"))
    t.start()
    while not events:
        threading.Event().wait(0.01)
    sink.answer_question(events[0]["id"], "  ")
    t.join(timeout=5)
    assert not t.is_alive()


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
    while not events:
        threading.Event().wait(0.01)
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


def test_simple_events_strip_markup_and_diff_stays_raw():
    sink, events = make()
    sink.begin("t")
    sink.info("[dim]hola[/]")
    sink.step(1, 2, "[bold]x[/]")
    sink.panel("[a]b", "[b]T[/]", "diff", "")
    sink.panel("[dim]c[/]", "[b]T[/]", "text", "[i]s[/]")
    sink.say("[red]z[/]")
    sink.clear()
    assert [e["type"] for e in events] == ["info", "step", "panel", "panel", "say"]
    assert events[0]["text"] == "hola" and events[1] == {"type": "step", "turn": "t", "i": 1, "n": 2, "text": "x"}
    assert events[2]["body"] == "[a]b" and events[2]["title"] == "T"
    assert events[3]["body"] == "c" and events[3]["title"] == "T" and events[3]["subtitle"] == "s"


def test_thinking_updates_and_ends_even_on_error():
    sink, events = make()
    with pytest.raises(ValueError):
        with sink.thinking("a") as st:
            st.update("[dim]b…[/]")
            raise ValueError
    assert [(e["type"], e.get("text")) for e in events] == [
        ("thinking", "a"), ("thinking", "b…"), ("thinking_end", None)]
