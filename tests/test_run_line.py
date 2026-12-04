from kibo import __main__ as m
from kibo import agent, ui


def test_nuevo_returns_fresh_session():
    s = agent.Session()
    s.turns = [("a", "b")]
    assert m.run_line("/nuevo", s, None).turns == []


def test_unknown_command_warns(rec_sink):
    m.run_line("/xyz", agent.Session(), None)
    assert rec_sink.calls[-1][0] == "warn"


def test_deshacer_without_folder_is_unknown(rec_sink):
    m.run_line("/deshacer", agent.Session(), None)
    assert rec_sink.calls[-1][0] == "warn"


def test_text_goes_to_handle(monkeypatch):
    seen = []
    monkeypatch.setattr(m, "handle", lambda text, session, mode: seen.append((text, mode)))
    s = agent.Session()
    assert m.run_line("hola", s, None) is s
    assert seen == [("hola", ui.MODEL_FORCE[ui.settings["model"]])]


def test_modelo_with_argument_sets_model(monkeypatch):
    seen = []
    monkeypatch.setattr(ui, "set_model", seen.append)
    m.run_line("/modelo auto", agent.Session(), None)
    assert seen == ["auto"]


def test_commands_app_drops_terminal_only_commands():
    cmds = m.commands_app(None, with_skills=False)
    assert "/nuevo" in cmds and not {"/salir", "/ayuda", "/limpiar", "/modelo"} & cmds.keys()  # the app has its own model picker
    assert "/deshacer" not in cmds and m.COMMANDS_APP == cmds
