"""A link the owner pastes is read and cited, not searched for and flagged as invented."""

import pytest

from kibo import __main__ as main
from kibo import agent, config, router, ui, web

URL = "https://example.com/articulo"


@pytest.mark.parametrize("q", [f"resúmeme {URL}", f"¿qué dice {URL}?", f"mira esto ({URL})."])
def test_a_link_wants_the_web(q):
    assert router.wants_web(q) == "has pegado un enlace" and web.links(q) == [URL]


def test_no_web_wins():
    assert router.wants_web(f"sin buscar en internet, ¿qué es {URL}?") == ""


def test_reads_the_pasted_page_instead_of_searching(monkeypatch):
    monkeypatch.setattr(web, "search", lambda *a, **k: pytest.fail("searched instead of reading the link"))
    monkeypatch.setattr(web, "fetch", lambda u, chars=0: "Texto del artículo" if chars == web.LINK_CHARS else "")
    ctx = web.context(f"resume {URL}")
    assert ctx.urls == [URL] and "[1] " + URL + "\nTexto del artículo" in ctx.block and web.last_error == ""


def test_a_page_that_cannot_be_read_is_said(monkeypatch):
    monkeypatch.setattr(web, "fetch", lambda u, chars=0: "")
    ctx = web.context(f"resume {URL}")
    assert ctx.urls == [URL] and "NO SE PUDO LEER" in ctx.block and URL in web.last_error


def test_follow_up_reads_the_same_page(monkeypatch):
    monkeypatch.setattr(web, "search", lambda *a, **k: pytest.fail("searched"))
    monkeypatch.setattr(web, "fetch", lambda u, chars=0: "más texto")
    assert web.context("¿y qué más dice?", f"resume {URL}", follow=True).urls == [URL]


def test_secret_in_link_is_not_fetched(monkeypatch):
    monkeypatch.setattr(web, "fetch", lambda *a, **k: pytest.fail("fetched a secret"))
    assert web.context(f"lee https://x.com/?key=sk-ant-api03-{'a' * 40}") is None


def test_pasted_link_is_a_source_not_an_invented_one(capsys):
    ui.answer(f"El artículo dice X [1]. Fuente: {URL}", "foco", 1.0, urls=[URL], extra="🌐 internet")
    out = capsys.readouterr().out
    assert "inventado" not in out and ui.last.sources == [URL]
    ui.answer(f"Fuente: {URL}", "foco", 1.0)  # the same answer with no page read is flagged
    assert "inventado" in capsys.readouterr().out


def test_web_off_says_the_link_is_not_opened(monkeypatch, capsys):
    monkeypatch.setattr(config, "WEB_ANSWERS", False)
    monkeypatch.setattr(web, "context", lambda *a, **k: pytest.fail("used the web while it is off"))
    monkeypatch.setattr(agent, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no model in tests")))
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    monkeypatch.setattr(main.server, "ensure", lambda p: None)
    monkeypatch.setattr(main.delegate, "should_escalate", lambda *a: False)
    main.handle_one(f"resume {URL}", agent.Session(), None, allow_npu=False)
    assert "no abro el enlace" in capsys.readouterr().out


def test_page_footnotes_are_dropped(monkeypatch):
    class R:
        status_code, headers, text, url = 200, {"content-type": "text/html"}, "<html></html>", URL
    monkeypatch.setattr(web.httpx, "get", lambda *a, **k: R())
    import trafilatura
    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: "Valencia[15] y arroz[17][21] [cita requerida]")
    assert web.fetch(URL) == "Valencia y arroz"


def test_web_off_current_question_warns_and_tells_the_model_not_to_invent(monkeypatch, capsys):
    # 2026-12-05: web off in Ajustes, «¿Qué tiempo hace hoy en Madrid?» → «7 °C, viento SO» with no warning.
    monkeypatch.setattr(config, "WEB_ANSWERS", False)
    monkeypatch.setattr(web, "context", lambda *a, **k: pytest.fail("used the web while it is off"))
    seen = {}
    monkeypatch.setattr(agent, "run", lambda req, route, *a, **k: (seen.update(no_web=route.no_web),
                                                                    (_ for _ in ()).throw(RuntimeError("no model")))[1])
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    monkeypatch.setattr(main.server, "ensure", lambda p: None)
    monkeypatch.setattr(main.delegate, "should_escalate", lambda *a: False)
    main.handle_one("¿Qué tiempo hace hoy en Madrid?", agent.Session(), None, allow_npu=False)
    assert "desactivado en Ajustes" in capsys.readouterr().out and "desactivado" in seen["no_web"]


def test_a_page_brings_its_main_image(monkeypatch):
    """2026-12-06: «el enlace del escudo del Sevilla» gave pages, never the crest. A page's main image (og:image)
    goes with its text, so the model can give it as a real link."""
    page = ('<html><head><meta property="og:image" content="/img/escudo.png"><title>Escudo</title></head>'
            '<body><article><p>' + "El escudo del club tiene una historia larga. " * 20 + '</p></article></body></html>')

    class R:
        status_code, headers, text, url = 200, {"content-type": "text/html"}, page, "https://club.example/escudo"
    monkeypatch.setattr(web.httpx, "get", lambda *a, **k: R())
    out = web.fetch("https://club.example/escudo")
    assert out.startswith("El escudo del club") and out.endswith("Imagen principal de la página: https://club.example/img/escudo.png")
