"""Every behaviour the owner has relied on or reported broken. Fast (no models, no network): `uv run pytest`.

When the owner reports a regression, add the exact phrase here first, then fix it.
"""


import pytest

from kibo import agent, core, lang, router, ui, voice


# --- current information → web search -------------------------------------------------------------------------
@pytest.mark.parametrize("q", [
    "cual es la ultima novedad de antrhopic",          # 2026-12-03: answered from memory
    "¿cuáles son los mejores coches a día de hoy?",     # 2026-12-03: answered with 2024/2025 data
    "noticias de hoy", "¿qué tiempo hace hoy en Sevilla?", "precio actual del bitcoin",
    # 2026-12-03 (evening): none of these searched
    "Cuéntame algo interesante que haya sucedido en la actualidad sobre inteligencia artificial.",
    "Tell me something interesting about OpenAI in the recent week.",
    "Search on internet something interesting about OpenAI in the recent week, please.",
    "busca en internet qué ha sacado Apple", "look it up online: best laptops",
])
def test_needs_web(q):
    assert router.wants_web(q)          # even without the Apple model (Windows/Linux, or it is off)


@pytest.mark.parametrize("q", ["explícame qué es un LLM", "¿cómo se llama mi proyecto principal?",
                               "dame ideas para cenar", "sin buscar en internet, ¿qué es la última milla?"])
def test_no_web(q):
    assert not router.wants_web(q)


def test_web_request_is_an_answer_not_a_research_proposal():
    assert router.route("busca en internet qué ha sacado Apple").skill == "query-vault"   # went to propose-research
    assert router.route("investiga en internet las novedades de Django").skill == "query-vault"
    assert router.route("investiga el tema de los embeddings y propón qué aprender").skill == "propose-research"


def test_the_apple_model_decides_the_rest(monkeypatch):
    from kibo import npu
    seen = []
    monkeypatch.setattr(npu, "available", lambda: True)
    monkeypatch.setattr(npu, "ask", lambda q, i, timeout=0: (seen.append(q), "WEB")[1])
    router.wants_web.cache_clear()
    assert router.wants_web("¿Cómo va el Barça en la liga?")       # «quién es el entrenador» is now a rule
    assert seen and "Barça" in seen[0]


def test_links_nobody_searched_are_flagged():
    out = "OpenAI lanzó GPT-4.5 [1] https://openai.com/index/gpt-4-5/ [2] https://openai.com/index/api-updates/"
    assert len(ui.stray_links(out, [])) == 2                        # Qwen invented these without searching
    assert ui.stray_links("ver https://elpais.com/x.html.", ["https://elpais.com/x.html"]) == []


# --- «pídele a Claude / ChatGPT»: the owner chose the AI ----------------------------------------------------------
@pytest.mark.parametrize("q, ex", [
    ("pídele a Claude que me haga un workflow", "claude"),
    ("pidele un workflow a chatgpt sobre tests", "chatgpt"),            # 2026-12-03: Gemma answered instead
    ("pásale esto a ChatGPT: resume este texto", "chatgpt"),
    ("Quiero que leas un archivo y dsp le pidas a claude que resuelva el primer apartado", "claude"),
    ("Pero quiero que tu generes el prompt y se lo madnes para que lo resuelva claude", "claude"),
    ("Pero que se lo madnes a claude directamente y me de la respuesta", "claude"),  # Qwen faked Claude's answer
    ("mándaselo a claude", "claude"), ("que lo resuelva Claude", "claude"), ("hazlo con claude", "claude"),
    ("pregúntale a cluade qué es un LLM", "claude"),
    ("¿qué opina claude de esto?", None), ("claude es mejor que gpt?", None),
    ("manda un correo a Pedro", None), ("pasa a limpio esto", None),
])
def test_explicit_executor(q, ex):
    assert router.explicit_executor(q)[0] == ex


def test_fake_delegation_is_flagged():
    assert ui.FAKE_DELEGATION.search("He generado el prompt y lo he enviado a Claude para que ejecute la tarea")
    assert ui.FAKE_DELEGATION.search("💻 Respuesta de Claude (Código generado)")
    assert not ui.FAKE_DELEGATION.search("Claude es un modelo de Anthropic")
    assert not ui.FAKE_DELEGATION.search("Puedes pedírselo con «pídele a Claude»")


# --- Kibo Core: which questions look at the folder ----------------------------------------------------------------
@pytest.mark.parametrize("q", [
    "Cuéntame de qué trata el ejercicio 2 de Django.",       # 2026-12-03: answered from memory
    "Dime los pasos para realizar el ejercicio 2 de Django",
    "¿cómo está resuelto el modelo de películas?",
    "¿qué hay en esta carpeta?", "resúmeme Ejercicio Django 1.docx",
])
def test_folder_questions(django, q):
    assert core.about_folder(q, django), django.folder.last_reason


@pytest.mark.parametrize("q", [
    "¿cuáles son los mejores coches a día de hoy?", "cual es la ultima novedad de antrhopic",
    "explícame qué es un LLM", "dame ideas para cenar", "What are the best cars right now?",
])
def test_general_questions_keep_the_normal_path(django, q):
    assert not core.about_folder(q, django)


def test_follow_up_of_a_general_answer_stays_out_of_the_folder(django):
    django.remember("cual es la ultima novedad de antrhopic", "Claude …")
    assert not core.about_folder("est info de donde la has sacado?", django)  # 2026-12-03: went to the folder


def test_follow_up_of_a_folder_answer_stays_in_the_folder(django):
    django.core_msgs = []
    assert core.about_folder("¿y la fianza cuánto es?", django)


# --- reading: documents, zips, the jail ---------------------------------------------------------------------------
def test_reads_documents_and_zips(django):
    ws = django.folder.ws
    assert "películas" in ws.read_file("Ejercicio Django 2.docx")
    listing = ws.read_file("Solución Ejercicio Django 2.zip")
    assert "main/models.py" in listing and ".env" not in listing
    assert "class Pelicula" in ws.read_file("Solución Ejercicio Django 2.zip/EjercicioDjango2/main/models.py")
    assert "main/models.py" in ws.find_files("models.py")
    with pytest.raises(core.Refused):
        ws.read_file("Solución Ejercicio Django 2.zip/EjercicioDjango2/.env")


def test_jail(tmp_path):
    (tmp_path / ".env").write_text("X=1")
    (tmp_path / "link").symlink_to("/etc")
    ws = core.Workspace(tmp_path.resolve())
    for bad in ("../x", "/etc/passwd", ".env", "link/passwd"):
        with pytest.raises(core.Refused):
            ws.read_file(bad)


# --- language and voice -------------------------------------------------------------------------------------------
def test_language():
    assert lang.detect("Can you give me a workflow to review my tests?") == "en"
    assert lang.detect("revisa el workflow de GitHub que te pasé") in ("es", None)
    assert agent.FIRST_PERSON.search("What is my main project called?")  # 2026-12-03: invented «EcoSphere»


def test_english_words_in_spanish_speech():
    for w in ("workflow", "GitHub", "feedback", "commit", "Claude"):
        assert voice.is_english_word(w), w
    for w in ("ejercicio", "fianza", "coches", "leer", "creer", "deshacer"):
        assert not voice.is_english_word(w), w


# --- answers: web citations are kept ------------------------------------------------------------------------------
def test_web_citations_in_note_format_are_sources():
    out = "El Sandero es el más vendido [[https://www.coches.net/x]]."
    assert agent.bad_links(out) == []
    urls = ["https://www.coches.net/x"]
    assert ui._url_links(out, urls).endswith("vendido [1].")


# --- briefings for an external AI: the file the request points to is sent literally ------------------------------
@pytest.mark.parametrize("q, name", [
    ("Quiero que analices el archivo de ejercicio 1 de Django y dsp le pidas a claude que resuelva el primer apartado",
     "Ejercicio Django 1.docx"),                              # 2026-12-03: Claude said it had no access to it
    ("hazme el primer apartado para el primer ejercicio de Django", "Ejercicio Django 1.docx"),
    ("pídele a claude que resuelva el segundo ejercicio de Django", "Ejercicio Django 2.docx"),
    ("el ejercicio de Django sin número", "Ejercicio Django.docx"),
    ("la solución del ejercicio 2", "Solución Ejercicio Django 2.zip"),
    ("Pero que se lo mandes a claude directamente", None),
])
def test_best_file(django, q, name):
    p = core.best_file(q, django.folder)
    assert (p.name if p else None) == name


def test_gather_sends_the_statement_without_a_model(django):
    text = core.gather("pídele a claude el primer apartado del ejercicio 1 de Django", django)
    assert "vinos" in text and text.startswith("[Ejercicio Django 1.docx]")
    django.remember("pídele a claude el primer apartado del ejercicio 1 de Django", "…")
    assert core.gather("Pero que se lo mandes a claude directamente", django) == text  # follow-up reuses it


# --- 2026-12-03 (second round) -----------------------------------------------------------------------------------
INDIE = "pidele a claude una recomendacion de un juego indie, que sea en una unica linea y la puntuacion sobre 5"


@pytest.mark.parametrize("q", [
    INDIE,                                                      # «línea» sent the Django folder to Claude
    "escríbeme el código de un juego de la serpiente en python", "dame pros y contras y/o riesgos",
])
def test_unrelated_requests_do_not_take_the_folder(django, q):
    assert not core.about_folder(q, django), django.folder.last_reason


@pytest.mark.parametrize("q", ["¿qué hace esta función?", "explícame la línea 42", "¿qué hay aquí?"])
def test_code_questions_with_this_take_the_folder(django, q):
    assert core.about_folder(q, django)


def test_follow_up_search_keeps_the_topic():
    from kibo import web
    q, recent = web.query_for("hablame de cosas mas recientes", "Hablame de algo interesante de OpenAI")
    assert "OpenAI" in q and recent                              # searched «cosas más recientes»: Ceuta, Vaticano…
    assert "OpenAI" not in web.query_for("noticias de hoy", "Hablame de OpenAI")[0]
    assert "Apple" in web.query_for("¿y de eso qué hay de nuevo hoy?", "qué es el Vision Pro de Apple")[0]


def test_no_daily_limit_when_zero(monkeypatch):
    from kibo import delegate
    monkeypatch.setattr(delegate, "MAX_DELEGATIONS_PER_DAY", 0)
    assert delegate.budget_left() >= delegate.UNLIMITED and "sin límite" in delegate.budget_text()


@pytest.mark.parametrize("q", [
    "Quiero que primero tu analices el ejercicio 1 de Django, y dsp le pidas a Claude que resuelva el primer apartado "
    "a partir de tu propuesta sobre el ejercicio",               # limit hit → Gemma asked «¿lo envío?»
    "analiza tú el ejercicio 2 y luego pásaselo a claude", "pídele a claude que lo haga con tu análisis",
])
def test_local_first_then_claude(q):
    assert router.explicit_executor(q)[0] == "claude" and router.local_first(q)


@pytest.mark.parametrize("q", ["pídele a claude que resuelva el ejercicio 1", INDIE, "que lo resuelva Claude"])
def test_plain_delegation_is_not_local_first(q):
    assert not router.local_first(q)


def test_briefing_carries_the_local_analysis():
    from kibo import delegate
    b = delegate.build_briefing("resuelve el apartado a", "explicit", "", "[Ejercicio.pdf]\nVinos", "Ejercicios Django",
                                "Modelo: Vino, Pais, TipoUva")
    assert "KIBO'S ANALYSIS" in b.text and "TipoUva" in b.text and "owner" not in b.text


def test_follow_up_search_is_rewritten_as_a_full_question(monkeypatch):
    from kibo import npu, web
    monkeypatch.setattr(npu, "available", lambda: True)
    monkeypatch.setattr(npu, "ask", lambda q, i, timeout=0: "entrenador del Real Madrid")
    searched = []
    monkeypatch.setattr(web, "search", lambda q, n=6, recent=False: (searched.append(q), [])[1])
    web.context("¿y el del Madrid?", "¿Quién es el entrenador del Barça?", follow=True)
    assert searched == ["entrenador del Real Madrid"]          # searched «el del Madrid»: AVE trains, Ancelotti


def test_follow_up_rewrite_keeps_the_borrowed_topic(monkeypatch):
    # live_smoke 2026-12-05: the Apple model wrote «GPT-6.2 Astra novedades» (from the answer) and lost «OpenAI».
    from kibo import npu, web
    monkeypatch.setattr(npu, "available", lambda: True)
    monkeypatch.setattr(npu, "ask", lambda q, i, timeout=0: "GPT-6.2 Astra novedades")
    searched = []
    monkeypatch.setattr(web, "search", lambda q, n=6, recent=False: (searched.append(q), [])[1])
    web.context("hablame de cosas mas recientes", "Hablame de algo interesante de OpenAI", follow=True)
    assert "OpenAI" in searched[0] and "Astra" in searched[0]


def test_uncited_web_answer_still_lists_the_pages(capsys):
    ui.answer("Algo de OpenAI.", "foco", 1.0, urls=["https://a.com/x", "https://b.com/y"], extra="🌐 internet")
    out = capsys.readouterr().out
    assert "sin fuentes" not in out and "leyó 2 páginas" in out and ui.last.sources == ["https://a.com/x",
                                                                                       "https://b.com/y"]


# --- skill «escribir código python de manera profesional» -------------------------------------
# The draft came with «Never: buscar información en internet» (he never said so), and «que sí pueda buscar en
# internet» returned exactly the same skill.
def _draft(**kw):
    from kibo.skills import SkillDraft
    return SkillDraft(name=kw.get("name", "generar-codigo-python-pro"), description="Cuando pida código Python",
                      instructions="1. Escríbelo limpio.", web=kw.get("web", False))


def _legacy(**kw):
    base = dict(name="generar-codigo-python-pro", title="Código Python profesional", summary="s", trigger="t",
                keywords=["escribe código python profesional", "genera script python de calidad"],
                tools=["semantic_search", "read_note"], weight="complex", inputs=["i"], steps=["a", "b"],
                output="o", never=["buscar información en internet"])
    base.update(kw)
    return base


def test_skill_prompt_does_not_add_rules_the_owner_did_not_ask_for():
    from kibo import skills
    p = skills._schema_prompt("quierp crear una skill para escribir codigo python de manera profesional")
    assert "no añadas reglas" in p and "web" in p


def test_skill_edit_puts_the_owners_change_first():
    from kibo import skills
    p = skills._schema_prompt("x", "que si pueda buscar en internet", _draft())
    assert "que si pueda buscar en internet" in p and "manda" in p


def test_skills_can_use_the_web():
    from kibo import planner, skills
    assert "web_search" in skills.SkillDraft(**_legacy(tools=["semantic_search", "web_search"])).tools
    assert planner.allowed("x", ["web_search"]) is not None


def test_a_skill_is_a_name_a_description_and_instructions():
    """2026-12-06: «demasiados parámetros y pautas»: like a Claude skill."""
    from kibo import skills
    d = skills.SkillDraft(name="Escudo Sevilla", description="Cuando pida el escudo del Sevilla: le mando el enlace.",
                          instructions="Responde solo con el enlace del escudo.")
    assert not skills.validate(d) and d.name == "escudo-sevilla" and d.title == "Escudo sevilla"
    text = skills.render(d)
    for gone in ("trigger", "keywords", "weight", "## Steps", "## Never", "## Inputs", "executor"):
        assert gone not in text
    from kibo.vaulttools.lint import parse_frontmatter
    assert skills.unquote(parse_frontmatter(text)["description"]) == d.description
    assert d.tools == skills.READ_TOOLS
    errs = skills.validate(skills.SkillDraft(name="", description="", instructions=""))
    assert errs == ["ponle un nombre", "describe qué hace y cuándo usarla", "escribe qué debe hacer Kibo"]


def test_older_skill_drafts_still_load():
    from kibo import skills
    d = skills.SkillDraft(**_legacy(never=["inventar datos"]))
    assert d.description == "s t" and d.instructions.startswith("1. a\n2. b") and "Nunca: inventar datos" in d.instructions


def test_skill_edit_that_changes_nothing_is_retried_then_reported(monkeypatch):
    from kibo import __main__ as chat
    from kibo import skills, ui
    monkeypatch.setattr(chat.sys.stdin, "isatty", lambda: True, raising=False)
    calls, warned = [], []
    def drafter(text, fb="", prev=None):
        calls.append(fb)
        return _draft()                                     # the model ignores the change, as it did for him
    monkeypatch.setattr(skills, "draft_local", drafter)
    monkeypatch.setattr(chat.executors, "default", lambda: None)
    answers = iter(["l", "e", "que si pueda buscar en internet", "n"])
    monkeypatch.setattr(ui, "ask", lambda *a, **k: next(answers))
    monkeypatch.setattr(ui, "warn", lambda m: warned.append(m))
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    chat.create_skill_flow("quierp crear una skill para escribir codigo python de manera profesional")
    assert len(calls) == 3 and any("no he conseguido" in w.lower() for w in warned)


def test_web_skills_search_before_running(monkeypatch):
    from kibo import planner
    monkeypatch.setattr(planner, "tools_for", lambda s: ["read_note", "web_search"] if s == "mi-skill" else [])
    assert planner.uses_web("mi-skill") and not planner.uses_web("query-vault")


# --- /mal after a Kibo Core answer was attached to the previous chat action ------------------
def test_feedback_goes_to_the_last_answer_even_in_a_folder(monkeypatch, tmp_path):
    import json
    from kibo import __main__ as chat
    from vaultlib import today_str
    log = chat.VAULT / "raw" / "actions" / f"{today_str()}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"ts": "T1", "kind": "action", "request": "quierp crear una skill"},
            {"ts": "T2", "kind": "action", "request": "[skill] x"},
            {"ts": "T3", "kind": "action", "request": "[core:Documents] creame un documento word"}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    seen = []
    monkeypatch.setattr(chat.subprocess, "run", lambda args, **k: seen.append(args))
    chat.feedback("si pido un documento word sin especificar nada sera uno en blanco", "negative")
    assert seen and seen[0][seen[0].index("--ref") + 1] == "T3"
    log.unlink()


# --- 2026-12-03 night (Kibo Core in a Documents folder) ------------------------------------------------------------
def test_current_events_go_to_the_web_even_if_a_file_shares_a_word(django):
    """It answered from memory («no tengo acceso a internet»): «criptografía» matched a file name."""
    (django.folder.ws.root / "Presentacion_Criptografia.pptx").write_bytes(b"")
    q = "quiero que me digas que esta pasando en el mundo de la criptografia y la IA ahora mismo"
    assert not core.about_folder(q, django), django.folder.last_reason
    django.core_msgs = []  # right after a folder answer, too
    assert not core.about_folder(q, django), django.folder.last_reason


@pytest.mark.parametrize("q", ["quiero que borres los dos ultimos documentos",
                               "Y ahora un excel sobre el mercado de los coches con: precio, vida util, color"])
def test_folder_work_with_current_words_stays_in_the_folder(django, q):
    assert core.about_folder(q, django), q


def test_reply_language_is_said_even_in_the_default_language():
    """After English voice turns it kept answering in English to Spanish messages."""
    lang.set_for("quiero que borres los dos ultimos documentos")
    assert "español" in lang.hint(always=True) and lang.hint() == ""


def test_retry_after_a_failure_means_the_failed_request(django, monkeypatch):
    """«intentalo de nuevo» after the Excel failed redid the earlier presentation."""
    from kibo import server

    class Broken:
        def run_sync(self, *a, **k):
            raise RuntimeError("Exceeded maximum output retries (3)")
    from kibo.config import PROFILES
    monkeypatch.setattr(server, "current", lambda: {"model": PROFILES["diario"].model})
    monkeypatch.setattr(server, "touch", lambda **k: None)
    monkeypatch.setattr(django.folder, "agent_for", lambda p: Broken())
    assert core.answer_one("Y ahora un excel sobre los coches", django, "diario") is None
    assert "un excel sobre los coches" in django.folder.note and "inténtalo de nuevo" in django.folder.note


def test_web_follow_up_query_sees_the_previous_answer(monkeypatch):
    """«Háblame en más detalle de esta vulnerabilidad»: «esta» is in the answer (ML-KEM), not in the question (RSA);
    the second answer repeated the first one."""
    from kibo import npu
    seen = []
    monkeypatch.setattr(npu, "available", lambda: True)
    monkeypatch.setattr(npu, "ask", lambda prompt, system, timeout=0: seen.append(prompt) or "vulnerabilidad ML-KEM")
    npu.search_query("Hablame un poco en mas detalle de esta vulnerabilidad",
                     "cuentame que ha pasado con el descifrado de RSA con respecto a la IA",
                     "un modelo de IA descubrió una vulneración en ML-KEM y ML-DSA")
    assert "ML-KEM" in seen[0]


# --- /skill-name runs that skill ---------------------------------------------------------------------------------
def test_route_force_skill():
    r = router.route("lo que sea", force_skill="daily-close")
    assert r.skill == "daily-close" and "skill /daily-close elegida por ti" in r.reasons


def test_slash_names_has_core_skills():
    from kibo import skills
    assert "query-vault" in skills.slash_names() and "/query-vault" in __import__("kibo.__main__").__main__.commands_app(None)


def test_slash_skill_forces_it(monkeypatch):
    from kibo import __main__ as m
    seen = []
    monkeypatch.setattr(m, "handle_one", lambda text, session, forced, **k: seen.append((text, k["force_skill"])))
    m.run_line("/daily-close hoy", agent.Session(), None)
    m.run_line("/daily-close", agent.Session(), None)
    assert seen == [("hoy", "daily-close"), ("Usa la skill «Daily close».", "daily-close")]


def test_core_turn_after_photo_swaps_back_to_text_server(django, monkeypatch):
    """Same Qwen3.5 repo on the vision server: Core skipped ensure() and ran its tools on mlx_vlm.server."""
    from kibo import server
    from kibo.config import PROFILES

    class Broken:
        def run_sync(self, *a, **k):
            raise RuntimeError("stop here")
    ensured = []
    monkeypatch.setattr(server, "current", lambda: {"model": PROFILES["diario"].model, "kind": "vision"})
    monkeypatch.setattr(server, "ensure", lambda p, timeout=300, vision=False: ensured.append((p.name, vision)))
    monkeypatch.setattr(server, "touch", lambda **k: None)
    monkeypatch.setattr(django.folder, "agent_for", lambda p: Broken())
    core.answer_one("¿qué hace views.py?", django, "diario")
    assert ensured == [("diario", False)]


def test_compare_with_a_missing_adapter_says_so_without_loading_a_model(monkeypatch):
    from kibo import finetune
    monkeypatch.setattr(finetune.server, "stop", lambda: pytest.fail("stopped the model server"))
    assert finetune.compare("/no/existe")["status"] == "adapter not found"


def test_a_question_starting_with_y_follows_the_previous_one():
    # 2026-12-05 in the app: after the 2026 World Cup, «¿y quién fue el máximo goleador?» searched the all-time one.
    s = agent.Session()
    assert not s.follow_up("¿y quién fue el máximo goleador?")  # nothing to follow yet
    s.turns.append(("¿Quién ganó el último Mundial de fútbol masculino?", "España"))
    assert s.follow_up("¿y quién fue el máximo goleador del torneo?") and s.follow_up("Y cuándo fue la final")
    assert not s.follow_up("Yo quiero saber quién ganó la Liga de 2025 en España")  # «Yo», not «y»


def test_core_skips_a_model_that_is_not_downloaded(monkeypatch):
    # 2026-12-05: the Coder from kibo init was not downloaded; Core picked it and failed «generation thread died».
    from kibo import config, memory, server
    from kibo.config import Profile
    code = Profile("code", "mlx-community/no-descargado", 10, 8192, "")
    monkeypatch.setitem(config.PROFILES, "code", code)
    monkeypatch.setattr(memory, "available_gb", lambda: 64.0)
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(server, "downloaded", lambda m: m != code.model)
    assert core.pick_profile()[0].name != "code"
    monkeypatch.setattr(server, "downloaded", lambda m: True)
    assert core.pick_profile()[0].name == "code"


def test_chat_does_not_pick_a_model_that_is_not_downloaded(monkeypatch):
    from kibo import config, memory, server
    from kibo.config import Profile
    monkeypatch.setitem(config.PROFILES, "foco", Profile("foco", "mlx-community/no-descargado", 10, 8192, ""))
    monkeypatch.setattr(agent, "PROFILES", config.PROFILES)
    monkeypatch.setattr(memory, "available_gb", lambda: 64.0)
    monkeypatch.setattr(server, "current", lambda: None)
    monkeypatch.setattr(server, "downloaded", lambda m: m != "mlx-community/no-descargado")
    c = agent.choose_profile(router.Route(skill="query-vault", weight="complex", delegate=False, reasons=[]))
    assert c.profile.name == config.DEFAULT_PROFILE and "no está descargado" in c.note


@pytest.mark.parametrize("q", ["¿Qué skills tengo?", "¿Cuáles son mis skills?", "dime mis habilidades",
                               "lista las skills", "What skills do I have?"])
def test_which_skills_is_answered_from_the_list(q):
    # 2026-12-05: «¿Qué skills tengo?» got «perfil y preferencias, cola de aprendizaje» from the model.
    from kibo import __main__ as chat
    assert chat.SKILLS_Q.search(q)


@pytest.mark.parametrize("q", ["créame una skill para resumir reuniones", "hazme una skill nueva",
                               "¿qué tiempo hace?"])
def test_other_questions_are_not_the_skills_list(q):
    from kibo import __main__ as chat
    assert not chat.SKILLS_Q.search(q)


def test_skills_list_names_the_real_skills(capsys):
    from kibo import __main__ as chat
    out = chat.list_skills_flow()
    assert "Las de Kibo:" in out and "Daily close" in out


def test_a_web_skill_is_told_the_search_is_already_done(monkeypatch):
    # 2026-12-05 live_smoke: «Lanza una búsqueda web» in the owner's skill → the model called web_search (not a
    # tool) four times and the turn failed.
    from kibo import server, trajectory, web
    from kibo.config import PROFILES
    seen = []

    class Fake:
        def run_sync(self, prompt, message_history=None):
            seen.append(prompt)
            return type("R", (), {"output": "ok", "all_messages": lambda self: [], "new_messages": lambda self: [],
                                  "usage": lambda self: None})()
    monkeypatch.setattr(agent, "_agent", lambda *a, **k: Fake())
    monkeypatch.setattr(server, "ensure", lambda p: None)
    monkeypatch.setattr(server, "touch", lambda **k: None)
    monkeypatch.setattr(trajectory, "record", lambda **k: None)
    r = router.Route(skill="buscar-actualidad-web", weight="routine", delegate=False, reasons=[], tools=[],
                     web=web.WebContext("coches", ["https://a.com"], "[1] https://a.com\nTexto"))
    try:
        agent.run("¿mejores coches hoy?", r, agent.Choice(PROFILES["diario"], 8.0), agent.Session())
    except Exception:  # noqa: BLE001  (what happens after the model call does not matter here)
        pass
    assert seen and "No hay ninguna herramienta para buscar" in seen[0] and "Texto" in seen[0]


# --- 2026-12-05 testing the app ---------------------------------------------------------------------------------
def test_app_can_create_skills_and_plans(monkeypatch):
    """The app has no tty but asks through its sink: «Crear skills necesita tu confirmación» blocked it."""
    from kibo import __main__ as chat
    from kibo import skills
    monkeypatch.setattr(chat.sys.stdin, "isatty", lambda: False, raising=False)
    from unittest.mock import MagicMock
    monkeypatch.setattr(ui, "_sink", MagicMock())
    asked = []
    monkeypatch.setattr(ui, "ask", lambda q, *a, **k: asked.append(q) or "n")
    monkeypatch.setattr(ui, "warn", lambda m: pytest.fail(m) if "confirmación" in m else None)
    monkeypatch.setattr(chat.executors, "default", lambda: None)
    monkeypatch.setattr(skills, "draft_local", lambda *a: _draft())
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    chat.create_skill_flow("Crea una skill que cuando la nombre me mande el enlace del escudo del sevilla")
    assert any("guardar" in q for q in asked)


def test_turning_voice_off_stops_it(monkeypatch, tmp_path):
    """2026-12-05: «si lo desactivas, sigue hablando»."""
    from kibo.app.runner import Runner
    stopped = []
    monkeypatch.setattr(voice, "stop_speaking", lambda: stopped.append(1))
    Runner.settings(object.__new__(Runner), speak=False)
    assert stopped


def test_source_checkout_reports_its_own_version():
    """2026-12-05: Settings said «Instalada: 0.2.0» on 0.3.1 (an editable install freezes its metadata)."""
    import tomllib
    from pathlib import Path

    import kibo
    want = tomllib.loads((Path(kibo.__file__).parent.parent / "pyproject.toml").read_text())["project"]["version"]
    assert kibo.version() == want


def test_chat_creates_documents_in_its_own_files(monkeypatch, tmp_path):
    """2026-12-05: in the app's chat «créame un Word» got «no puedo generar el archivo directamente»."""
    from kibo import __main__ as chat
    seen = []
    monkeypatch.setattr(core, "answer_one", lambda text, s, forced=None: seen.append(s.folder) or "ok")
    s = agent.Session(files_dir=tmp_path / "files")
    out = chat.handle_one("Quiero que me crees un documento Word de una página sobre la política española actual.",
                          s, None)
    assert out == "ok" and seen[0].ws.root == (tmp_path / "files").resolve() and seen[0].label == "chat"
    assert s.folder is None and s.doc_folder is seen[0]       # later questions are plain chat again


def test_a_document_on_a_current_topic_reads_the_web_first(monkeypatch):
    """2026-12-05: Kibo Core wrote «el Gobierno actual, liderado por el PSOE» from memory."""
    from kibo import delegate, web
    monkeypatch.setattr(delegate, "web_enabled", lambda: True)
    monkeypatch.setattr(router, "wants_web", lambda t: "Apple Intelligence: necesita datos actuales")
    monkeypatch.setattr(web, "context", lambda q, *a, **k: web.WebContext(q, ["https://x.es"], "[1] datos de hoy"))
    block, urls = core.web_for_document("Generame un word de una pagina sobre la situacion politica en españa", None)
    assert "datos de hoy" in block and urls == ["https://x.es"]
    assert core.web_for_document("explícame este código", None) == ("", None)   # not a document: no search
    from kibo import npu                                       # «writing» → LOCAL for the general check
    monkeypatch.setattr(router, "wants_web", lambda t: "")
    monkeypatch.setattr(npu, "doc_needs_web", lambda t: "política" in t)
    assert core.web_for_document("Créame un Word sobre la política de hoy", None)[1] == ["https://x.es"]
    assert core.web_for_document("Créame un Word con una receta de tortilla", None) == ("", None)


def test_a_new_document_card_says_how_long_it_is(monkeypatch, tmp_path):
    """2026-12-05: the card dumped the whole text; he wants a short summary and the preview on demand."""
    from kibo import edits
    ws = core.Workspace(tmp_path)
    st = edits.Staging(ws)
    edits.create_document(st, "Informe.docx", "# Título\n\nUna frase de prueba con siete palabras.")
    panels = []
    monkeypatch.setattr(ui, "panel", lambda body, title="", kind="", subtitle="": panels.append(subtitle))
    monkeypatch.setattr(ui, "ask", lambda *a, **k: "n")
    monkeypatch.setattr(ui, "interactive", lambda: True)
    edits.review(st)
    assert panels and "palabras" in panels[0]


def test_where_was_it_saved_is_answered_from_what_was_written(django, monkeypatch):
    """2026-12-05 live: «Donde se ha guardado ese word» → Gemma proposed renaming it and deleting the original."""
    django.folder.last_written = ["Situacion_Politica_España.docx"]
    monkeypatch.setattr(django.folder, "agent_for", lambda p: pytest.fail("asked the model"))
    out = core.answer_one("Donde se ha guardado ese word", django, "diario")
    assert str(django.folder.ws.root / "Situacion_Politica_España.docx") in out
    assert not core.WHERE.search("guárdalo donde está el otro")


def test_the_document_search_is_about_its_topic():
    q = core.doc_topic("Quiero que me crees un documento Word de una página sobre la política española actual.")
    assert "política española actual" in q and "word" not in q.lower() and "página" not in q


def test_web_marks_stay_out_of_documents(tmp_path):
    from kibo import edits
    st = edits.Staging(core.Workspace(tmp_path), web=True)
    edits.create_document(st, "a.md", "El PP ganó [3]. Vox [1, 2] pacta.")
    assert next(iter(st.changes.values())).new.decode().strip() == "El PP ganó. Vox pacta."


def test_one_common_word_with_a_file_name_is_not_enough(monkeypatch, tmp_path):
    """live_smoke on main 2026-12-05: «una recomendación de un juego indie» sent the folder (a recommender exercise)."""
    from kibo import npu
    (tmp_path / "Sistema recomendacion peliculas.pdf").write_bytes(b"x")
    ws = core.Workspace(tmp_path)
    s = agent.Session(folder=core.Folder(ws, ""))
    monkeypatch.setattr(npu, "available", lambda: True)
    monkeypatch.setattr(router, "wants_web", lambda t: "")
    monkeypatch.setattr(core, "_npu_says_folder", lambda t, f: "")
    assert not core.about_folder("Una recomendacion de un juego indie, en una linea", s)
    assert core.about_folder("explícame la recomendacion de peliculas", s)        # two words: still the folder


@pytest.mark.parametrize("q", ["Te doy permiso", "Sí, hazlo", "vale", "gracias", "Yes please, go ahead", "no, déjalo",
                               "Generame un plan para publicitar la app Kibo",     # 2026-12-05: found another «Kibo»
                               "¿qué novedades tiene Kibo hoy?", "busca en internet qué es Kibo"])
def test_replies_and_kibo_never_search(monkeypatch, q):
    from kibo import npu
    router.wants_web.cache_clear()
    monkeypatch.setattr(npu, "needs_web", lambda t: True)    # 2026-12-05: Apple said WEB for «Te doy permiso»
    assert router.wants_web(q) == ""


def test_who_holds_an_office_searches():
    router.wants_web.cache_clear()
    assert router.wants_web("¿Quién es el presidente del Gobierno de España?")
    assert router.wants_web("who is the current CEO of Twitter")


def test_a_document_about_kibo_does_not_search(monkeypatch):
    from kibo import delegate, npu
    monkeypatch.setattr(delegate, "web_enabled", lambda: True)
    monkeypatch.setattr(npu, "doc_needs_web", lambda t: True)
    assert core.web_for_document("Créame un Word con las novedades de Kibo", None) == ("", None)


@pytest.mark.parametrize("q, yes", [
    ("Hazme una presentación sobre la historia de Roma", True), ("Créame un Excel para apuntar mis gastos", True),
    ("hazme un pdf con la receta de la paella", True), ("genera un csv con las capitales de Europa", True),
    ("escríbeme un markdown con mis tareas", True), ("prepárame un PowerPoint de 5 diapositivas sobre IA", True),
    ("hazme un documento de texto con un poema", True), ("créame un informe sobre el reciclaje", True),
    ("hazme un resumen del documento", False), ("¿Puedes generar documentos??", False),
])
def test_every_document_type_reaches_the_document_flow(q, yes):
    """2026-12-05: «no solo Word: los tipos que ya hacía la terminal»."""
    assert core.wants_write(q) is yes


def test_kibo_picks_my_skill_from_its_description_and_never_a_switched_off_one(monkeypatch):
    from kibo import npu, prompt, skills
    d = skills.SkillDraft(name="escudo-sevilla", description="Cuando pida el escudo del Sevilla, le mando el enlace.",
                          instructions="Responde solo con el enlace del escudo del Sevilla.")
    path = skills.SKILLS_DIR / "escudo-sevilla.md"
    path.write_text(skills.render(d), encoding="utf-8")
    try:
        asked = []
        monkeypatch.setattr(npu, "available", lambda: True)
        monkeypatch.setattr(npu, "ask", lambda q, i, timeout=0: asked.append(q) or "1")
        assert router.route("mándame el escudo del Sevilla").skill == "escudo-sevilla"
        assert "Cuando pida el escudo" in asked[0]
        asked.clear()
        assert router.route("¿qué es un agujero negro?").skill == "query-vault" and not asked   # no word in common
        assert prompt.skill_text("escudo-sevilla") == "Responde solo con el enlace del escudo del Sevilla."
        skills.set_active("escudo-sevilla", False)
        assert router.route("mándame el escudo del Sevilla").skill == "query-vault"
        assert "escudo-sevilla" not in skills.slash_names()
        skills.set_active("escudo-sevilla", True)
        assert "escudo-sevilla" in skills.slash_names()
    finally:
        path.unlink(missing_ok=True)


def test_the_new_skill_preview_is_what_it_does_not_its_file(monkeypatch):
    """2026-12-06: he did not like the preview (frontmatter, keywords, tools)."""
    from unittest.mock import MagicMock

    from kibo import __main__ as chat
    from kibo import skills
    panels = []
    monkeypatch.setattr(ui, "_sink", MagicMock())
    monkeypatch.setattr(ui, "panel", lambda body, title="", kind="", subtitle="": panels.append((body, title, kind, subtitle)))
    monkeypatch.setattr(ui, "ask", lambda *a, **k: "n")
    monkeypatch.setattr(chat.executors, "default", lambda: None)
    monkeypatch.setattr(skills, "draft_local", lambda *a: _draft())
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    chat.create_skill_flow("Crea una skill para escribir código Python")
    body, title, kind, subtitle = panels[0]
    assert body.strip() == "1. Escríbelo limpio." and title.endswith("/generar-codigo-python-pro")
    assert kind == "md" and subtitle == "Cuando pida código Python" and "---" not in body


def test_asking_for_a_skill_again_does_it_again(monkeypatch):
    """2026-12-06: «/prueba1» three times in a row: only the first answered «Hola, ¿qué tal?»; the repeats were read
    as follow-ups («no repitas lo que ya dijiste») and it drifted to the fase 5 of Kibo."""
    from kibo import agent, server, skills, trajectory
    from kibo.config import PROFILES
    from kibo.router import route
    p = skills.SKILLS_DIR / "zz-saluda.md"
    p.write_text(skills.render(skills.SkillDraft(name="zz-saluda", description="Cuando diga zz-saluda, saluda.",
                                                 instructions="Di: Hola, ¿qué tal?")))
    seen = []

    class Fake:
        def run_sync(self, prompt, message_history=None):
            seen.append(prompt)
            return type("R", (), {"output": "Hola, ¿qué tal?", "all_messages": lambda s: [], "new_messages": lambda s: []})()
    monkeypatch.setattr(agent, "_agent", lambda *a, **k: Fake())
    monkeypatch.setattr(server, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(server, "touch", lambda **k: None)
    monkeypatch.setattr(trajectory, "record", lambda **k: None)
    session = agent.Session()
    session.remember("Usa la skill «Zz saluda».", "Hola, ¿qué tal?")
    try:
        r = route("Usa la skill «Zz saluda».", force_skill="zz-saluda")
        agent.run("Usa la skill «Zz saluda».", r, agent.Choice(PROFILES["diario"], ""), session)
    finally:
        p.unlink()
    assert "Sigue la conversación" not in seen[0] and "aunque ya lo hicieras antes" in seen[0]


# --- links and tools (2026-12-06) ----------------------------------------------------------------------------------
def test_made_up_links_are_removed_and_said():
    """The Sevilla skill said «enlace oficial: https://www.sevillafc.es/web/sevilla-fc/club/escudo»: a link in none of
    the results. Links come from what the model was given, or they go."""
    from kibo import web
    seen = "[1] Trámites — https://www.sevilla.org/servicios/movilidad/tramites | [2] Escudo — http://es.wikipedia.org/wiki/Sevilla_FC"
    out, bad = web.keep_real_links(
        "Mira [la web](https://www.sevillafc.es/web/sevilla-fc/club/escudo) y https://www.sevilla.org/servicios/movilidad/tramites/ "
        "o https://es.wikipedia.org/wiki/Sevilla_FC.", seen)
    assert bad == ["https://www.sevillafc.es/web/sevilla-fc/club/escudo"]
    assert "sevillafc.es" not in out and "Mira la web y https://www.sevilla.org" in out
    assert "https://es.wikipedia.org/wiki/Sevilla_FC" in out and "no te doy enlaces inventados" in out
    assert web.keep_real_links("Sin enlaces.", seen) == ("Sin enlaces.", [])


def test_seen_text_is_what_the_model_was_given_not_what_it_said():
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
    from kibo import web
    msgs = [ModelRequest(parts=[UserPromptPart(content="pregunta https://a.org/x")]),
            ModelResponse(parts=[ToolCallPart(tool_name="read_note", args={"path": "https://inventada.org"})]),
            ModelRequest(parts=[ToolReturnPart(tool_name="read_note", content="nota con https://b.org/y", tool_call_id="1")]),
            ModelResponse(parts=[TextPart(content="final con https://c.org/z")])]
    seen = web.seen_text(msgs)
    assert "https://a.org/x" in seen and "https://b.org/y" in seen
    assert "inventada" not in seen and "https://c.org/z" not in seen


def test_tools_giving_up_no_longer_ends_the_reply(monkeypatch):
    """«/prueba1»: «Tool 'read_note' exceeded max retries count of 4» was the whole answer. The note it wanted did
    not exist; now read_note says so instead of failing, and if the tools still give up Kibo answers without them."""
    from kibo import agent, server, trajectory
    from kibo.config import PROFILES
    from kibo.router import Route
    calls = []

    class Fake:
        def __init__(self, tools):
            self.tools = tools

        def run_sync(self, prompt, message_history=None):
            calls.append((self.tools, prompt))
            if self.tools != []:
                raise RuntimeError("Tool 'read_note' exceeded max retries count of 4")
            return type("R", (), {"output": "Hola que tal https://inventado.example/x",
                                  "all_messages": lambda s: [], "new_messages": lambda s: []})()
    monkeypatch.setattr(agent, "_agent", lambda profile, skill, thinking, tools=None: Fake(tools))
    monkeypatch.setattr(server, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(server, "touch", lambda **k: None)
    monkeypatch.setattr(trajectory, "record", lambda **k: None)
    res = agent.run("hola", Route("query-vault", "routine", False, [], tools=["read_note"]),
                    agent.Choice(PROFILES["diario"], 0), agent.Session())
    assert [c[0] for c in calls] == [["read_note"], []] and "sin llamarlas" in calls[1][1]
    assert res.answer.startswith("Hola que tal") and "inventado.example" not in res.answer


def test_read_note_of_a_missing_note_is_an_answer_not_an_error():
    import mcp_server
    out = mcp_server.read_note("wiki/pruebas/prueba1.md")
    assert "No se puede leer «wiki/pruebas/prueba1.md»" in out and "No la pidas otra vez" in out


def test_a_web_skill_searches_what_it_is_about_not_the_last_turn():
    from kibo import skills
    p = skills.SKILLS_DIR / "zz-sevilla.md"
    p.write_text(skills.render(skills.SkillDraft(name="zz-sevilla", web=True, instructions="Búscalo y dámelo.",
                 description="Proporciona el enlace al escudo del Sevilla FC. Úsala cuando digas /zz-sevilla.")))
    try:
        assert skills.web_query("zz-sevilla", "Usa la skill «Zz sevilla».") == "Proporciona el enlace al escudo del Sevilla FC."
        assert skills.web_query("zz-sevilla", "en grande").endswith("Sevilla FC. en grande")
        assert skills.web_query("query-vault", "hola") == ""
    finally:
        p.unlink()


@pytest.mark.parametrize("q,want", [
    ("Puedes editarme la skill zz-hola", "zz-hola"), ("mete eso en la skill /zz-hola", "zz-hola"),
    ("mejora la skill", ""), ("¿qué skills tengo?", None), ("¿qué tiempo hace en Sevilla?", None)])
def test_which_skill_the_owner_wants_changed(q, want):
    from kibo import __main__ as chat
    from kibo import skills
    p = skills.SKILLS_DIR / "zz-hola.md"
    p.write_text(skills.render(skills.SkillDraft(name="zz-hola", description="Saluda.", instructions="Di hola.")))
    try:
        assert chat.skill_to_edit(q) == want
    finally:
        p.unlink()


def test_a_skill_is_changed_from_the_chat_only_after_the_owners_yes(monkeypatch):
    """2026-12-06: «Puedes editarme la skill prueba2» → «no tengo la herramienta, cópialo a mano». The owner:
    Kibo should be able to change it, with the owner confirming; also «mete eso en la skill» after its idea."""
    from unittest.mock import MagicMock

    from kibo import __main__ as chat
    from kibo import skills
    p = skills.SKILLS_DIR / "zz-hola.md"
    p.write_text(skills.render(skills.SkillDraft(name="zz-hola", description="Saluda.", instructions="Di hola.")))
    (skills.INDEX).write_text(skills.INDEX.read_text() + "\n" + skills._row(skills.SkillDraft(
        name="zz-hola", description="Saluda.", instructions="x")) + "\n")
    monkeypatch.setattr(ui, "_sink", MagicMock())
    monkeypatch.setattr(chat.executors, "default", lambda: None)
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    seen = []

    def drafter(description, fb, before):
        seen.append((description, fb, before.instructions))
        return skills.SkillDraft(name="zz-hola", description="Saluda.", instructions="Di buenas tardes.")
    monkeypatch.setattr(skills, "draft_local", drafter)
    session = chat.agent.Session()
    session.turns.append(("¿cómo la mejorarías?", "Que diga buenas tardes."))
    try:
        monkeypatch.setattr(ui, "ask", lambda q, *a, **k: "n")
        chat.handle_one("mete eso en la skill zz-hola", session, None)
        assert "Di hola." in p.read_text()  # «n»: nothing changes
        assert seen[0][0] == "mete eso en la skill zz-hola" and "Que diga buenas tardes." in seen[0][1] and seen[0][2] == "Di hola."
        monkeypatch.setattr(ui, "ask", lambda q, *a, **k: "s" if "guardar" in q else "l")
        chat.handle_one("cambia la skill zz-hola para que diga buenas tardes", session, None)
        assert "Di buenas tardes." in p.read_text() and "status: active" in p.read_text()
    finally:
        p.unlink(missing_ok=True)


# ---------- 2026-12-07: the owner's round in Kibo.app ----------

DOC = ("\n\n[Adjunto: RESUMEN 2 TIS.docx]\nEl nacimiento del fanatismo: el monoteísmo, Akenatón y luego Teodosio. "
       "Ashoka y la tolerancia; y después las cruzadas.")


def _doc_turns(monkeypatch):
    """handle()/handle_one() up to the local model, which records what it was given."""
    from kibo import __main__ as chat
    from kibo import config, npu, web
    monkeypatch.setattr(config, "WEB_ANSWERS", True)
    monkeypatch.setattr(npu, "needs_web", lambda q: True)  # the worst case: the sentence alone looks current
    monkeypatch.setattr(npu, "beyond_doc", lambda q: False)
    monkeypatch.setattr(npu, "answer_from_vault", lambda q: pytest.fail("the Apple model has not seen the document"))
    monkeypatch.setattr(chat.planner, "is_complex", lambda q: False)
    monkeypatch.setattr(chat.server, "ensure", lambda p: None)
    monkeypatch.setattr(chat.delegate, "should_escalate", lambda *a: False)
    monkeypatch.setattr(agent, "log", lambda *a, **k: None)
    searched, given = [], []
    monkeypatch.setattr(web, "context", lambda *a, **k: searched.append(a[0]))
    monkeypatch.setattr(ui, "step", lambda *a: pytest.fail(f"split into steps: {a}"))

    def run(req, route, choice, session):
        given.append((req, route.docs))
        return agent.RunResult("respuesta", [], [], [], "diario", "m", 1.0)
    monkeypatch.setattr(agent, "run", run)
    return chat, searched, given


def test_an_attached_document_is_read_not_split_or_searched(monkeypatch):
    """2026-12-07: a Word attached → «1 de 2 / 2 de 2» with pieces of it in the chat, an answer from the web, then
    another book and author, then «no tengo acceso a ese Word». The document goes apart from the owner's words:
    never split, no web unless asked, and it stays for the questions about it."""
    chat, searched, given = _doc_turns(monkeypatch)
    s = agent.Session(docs=DOC)
    chat.handle("Dime de que trata este documento y algo interesante al respecto", s, None)
    assert given[-1] == ("Dime de que trata este documento y algo interesante al respecto" + DOC + chat.DOC_NOTE,
                         True) and not searched
    for q in ("De quien es ese libro que trata el word",
              "Me refiero al word que te he pasado de quien es el libro y como se llama"):
        chat.handle(q, s, None)
        assert DOC in given[-1][0] and not searched, q
    chat.handle("busca en internet quién era Ashoka", s, None)  # asked for the web: it may search
    assert searched
    chat.handle("¿Qué tiempo hace hoy en Madrid?", s, None)  # another subject: the document stays out
    assert DOC not in given[-1][0] and given[-1][1] is False


def test_files_made_in_the_chat_have_no_folders(tmp_path, monkeypatch):
    """2026-12-07: «créame un md para una skill» → skill-nvidia-ceo-firing/SKILL.md, a folder in the chat that the
    download could not reach («método no disponible»). The chat's files are loose files."""
    from kibo import edits
    seen = {}
    monkeypatch.setattr(core, "answer_one", lambda text, session, p=None: seen.update(st=session.folder.staging))
    s = agent.Session(files_dir=tmp_path / "f")
    core.document_in_chat("créame un md", s)
    with pytest.raises(core.Refused, match="sin carpetas"):
        edits.write_file(seen["st"], "skill-nvidia-ceo-firing/SKILL.md", "x")
    edits.write_file(seen["st"], "skill-nvidia-ceo-firing.md", "x")


@pytest.mark.parametrize("q", [
    "Quiero que me crees una skill que cuando la llame me mande el escudo del sevilla",   # 2026-12-07
    "créame una skill para resumir mis notas",
    "hazme una skill que me salude",
    "make me a skill that greets me",
])
def test_create_skill_requests(q):
    assert router.route(q).skill == "create-skill"


@pytest.mark.parametrize("q", [
    "Creame un md para una skill en la que al llamarla me genere un pdf de una pagina",   # a file, not a skill
    "¿crees que la skill prueba1 funciona bien?",
    "qué hace la skill prueba1",
])
def test_not_create_skill_requests(q):
    assert router.route(q).skill != "create-skill"


def test_an_action_the_answer_claims_but_did_not_happen_is_flagged(monkeypatch):
    """2026-12-07: «usa la skill del escudo sevilla» → «¡Listo! He generado el archivo… Puedes descargarlo» with no
    skill, no file and nothing to download."""
    chat, _, _ = _doc_turns(monkeypatch)
    monkeypatch.setattr(agent, "run", lambda *a: agent.RunResult(
        "¡Listo! He generado el archivo con el escudo del Sevilla FC. Puedes descargarlo ahora mismo.",
        [], [], [], "diario", "m", 1.0))
    warned = []
    monkeypatch.setattr(ui, "answer", lambda text, *a, **k: warned.append(a[3] if len(a) > 3 else k.get("warnings")))
    chat.handle_one("usa l askill del escudo sevilla", agent.Session(), None, allow_npu=False)
    assert any("no he creado" in w for w in warned[-1] or [])


def test_renaming_a_skill_from_the_chat_keeps_every_change(monkeypatch):
    """2026-12-07: «edítame la skill de prueba1 y ahora se llame prueba3, … que diga Espero que estés bien»: the card
    kept /prueba1, and «Cambiar algo» brought back the old phrase (the old description was sent as the request)."""
    from unittest.mock import MagicMock

    from kibo import __main__ as chat
    from kibo import skills
    p = skills.SKILLS_DIR / "zz-prueba1.md"
    p.write_text(skills.render(skills.SkillDraft(name="zz-prueba1", description="Cuando diga /zz-prueba1, dirá «Como "
                                                 "te encuentras».", instructions="1. Decir: Como te encuentras.")))
    skills.INDEX.write_text(skills.INDEX.read_text() + "\n" + skills._row(skills.SkillDraft(
        name="zz-prueba1", description="x", instructions="x")) + "\n")
    monkeypatch.setattr(ui, "_sink", MagicMock())
    monkeypatch.setattr(chat.executors, "default", lambda: None)
    monkeypatch.setattr(chat.agent, "log", lambda *a, **k: None)
    seen = []

    def drafter(request, fb, before):  # the model keeps the old name, as Qwen did
        seen.append((request, fb))
        return skills.SkillDraft(name=before.name, description=f"Cuando diga /{before.name}, saluda.",
                                 instructions="1. Decir: Espero que estés bien.")
    monkeypatch.setattr(skills, "draft_local", drafter)
    answers = iter(["l", "e", "más corto", "s"])
    monkeypatch.setattr(ui, "ask", lambda *a, **k: next(answers))
    q = ("Quiero que me edites la skill de zz-prueba1 y ahora se llame zz-prueba3, cuando la llame quiero que diga "
         "Espero que estes bien")
    try:
        chat.handle_one(q, chat.agent.Session(), None)
        new = skills.SKILLS_DIR / "zz-prueba3.md"
        assert new.is_file() and not p.exists() and "/zz-prueba3" in new.read_text()
        assert seen[0][0] == q  # the owner's words are the request, not the old description
        assert "se llame zz-prueba3" in seen[1][1] and "más corto" in seen[1][1]  # the 2nd round keeps the 1st
    finally:
        p.unlink(missing_ok=True)
        (skills.SKILLS_DIR / "zz-prueba3.md").unlink(missing_ok=True)


@pytest.mark.parametrize("q", [
    "Generame un .md que defina una skill que al nombrarla me mande una foto del escudo del sevilla",  # 2026-12-07
    "Pero quiero que lo crees tu y yo me lo descargo",
    "hazme un txt con la lista",
])
def test_a_file_to_make_in_the_chat(q):
    assert core.wants_write(q)


def test_yes_to_kibos_offer_searches_the_web(monkeypatch):
    """2026-12-07: «¿Qué puntuación tiene este libro?» → «no viene en el documento; si quieres lo busco» → «Sí,
    búscalo» → the document again; only «en internet» searched, and with the web skill's description as the query."""
    chat, searched, given = _doc_turns(monkeypatch)
    from kibo import npu
    monkeypatch.setattr(npu, "beyond_doc", lambda q: False)
    s = agent.Session(docs=DOC)
    s.remember("Que puntuacion tiene este libro", "El documento no incluye la puntuación. Si necesitas que busque la "
               "puntuación en internet, puedo hacerlo por ti.")
    chat.handle("Si buscalo", s, None)
    assert searched == ["Que puntuacion tiene este libro"] and given[-1][1]  # searched, the document still there
    s.remember("Si buscalo", "x")
    chat.handle("Buscalo en internet te estoy diciendo", s, None)
    assert searched[1] == "Que puntuacion tiene este libro"


@pytest.mark.parametrize("text,ok", [
    ("Si buscalo", True), ("Sí, búscalo", True), ("Búscalo", True), ("vale, búscalo en internet", True),
    ("Buscalo en internet te estoy diciendo", True), ("sí por favor", True),
    ("Sí, ¿y quién ganó?", False), ("búscame el precio del iPhone 16", False),
    ("si, busca quién es el autor", False)])
def test_bare_yes(text, ok):
    from kibo.__main__ import BARE_YES
    assert bool(BARE_YES.match(text)) is ok


def test_what_a_document_never_has_is_searched(monkeypatch):
    chat, searched, given = _doc_turns(monkeypatch)
    from kibo import npu
    monkeypatch.setattr(npu, "beyond_doc", lambda q: "puntuacion" in q)
    s = agent.Session(docs=DOC)
    chat.handle("Que puntuacion tiene este libro", s, None)
    assert searched and DOC in given[-1][0]
    chat.handle("Dime los puntos importantes de este documento", s, None)
    assert len(searched) == 1


def test_a_web_skill_answers_without_logging_tools(monkeypatch):
    """2026-12-07 (live_smoke): buscar-actualidad-web had only log_action left (web_search is done up front) and Qwen
    called it 40 times until the server refused («System message must be at the beginning»). Kibo logs every
    answer itself: a skill's own tools never include log_action, and nothing left means a plain answer."""
    from kibo import planner
    from kibo import skills as sk
    monkeypatch.setattr(sk, "dynamic", lambda: [{"name": "web-hoy", "tools": ["web_search", "log_action"]},
                                                {"name": "notas", "tools": ["read_note", "log_action"]}])
    assert planner.allowed("web-hoy", planner.tools_for("web-hoy")) == []
    assert planner.tools_for("notas") == ["read_note"]


def test_last_offer_names_where_to_search():
    """2026-12-10: «¿Busco en Goodreads o Amazon?» → «sí» searched the same thing again."""
    from kibo.__main__ import last_offer
    assert last_offer("No viene en el documento. ¿Busco en Goodreads o Amazon?") == "Busco en Goodreads o Amazon"
    assert last_offer("Es de Harari.") == ""
    assert last_offer("x " * 200 + "?") == ""


def test_note_once_ignores_numbers(capsys):
    from kibo import ui
    ui._noted.clear()
    ui.note_once("Aviso: solo 2.2 GB libres; el modelo diario puede ir lento.")
    ui.note_once("Aviso: solo 2.1 GB libres; el modelo diario puede ir lento.")
    ui.note_once("Otro aviso distinto.")
    out = capsys.readouterr().out
    assert out.count("GB libres") == 1 and "Otro aviso" in out


def test_beyond_doc_majority_vote(monkeypatch):
    from kibo import npu
    monkeypatch.setattr(npu, "available", lambda: True)
    for answers, want in ([["WEB", "DOC", "WEB"], True], [["DOC", "WEB", "DOC"], False], [["WEB", "WEB"], True]):
        it = iter(answers)
        monkeypatch.setattr(npu, "ask", lambda *a, **k: next(it))
        assert npu.beyond_doc("¿qué puntuación tiene este libro?") is want


def test_web_prompt_forbids_vague_figures():
    from kibo import web
    assert "sin fuente" in web.NO_MADE_UP and "[n]" in web.NO_MADE_UP


def test_the_history_repeats_what_was_sent_and_is_not_cut_every_turn():
    """2026-12-22: each follow-up made the model read the whole conversation again (1.9 s before the first word on
    the sixth): the hints under a question were missing from the history, so nothing it had read could be reused."""
    s = agent.Session()
    s.asked = ("¿y eso?", "¿y eso?\n\n(Sigue la conversación.)")
    s.remember("¿y eso?", "Esto.")
    s.remember("¿y eso?", "Lo otro.")  # asked again, answered by another model: the first one stays as it was
    assert s.messages()[0].parts[0].content.endswith("(Sigue la conversación.)")
    assert s.messages()[2].parts[0].content == "¿y eso?"
    starts = []
    for i in range(40):
        s.remember(f"pregunta {i}", "x" * 1500)
        starts.append(s.messages()[0].parts[0].content)
        assert sum(len(q) + len(a) for q, a in s.turns) <= agent.HISTORY_MAX
    assert sum(a != b for a, b in zip(starts, starts[1:])) <= 8
