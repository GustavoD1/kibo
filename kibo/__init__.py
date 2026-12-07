"""Kibo orchestrator (phase 2): router + model profiles + PydanticAI agent over the vault MCP server."""


def version() -> str:
    """Kibo's version. A source checkout reads pyproject.toml: an editable install freezes its metadata at install
    time (Settings said 0.2.0 on 0.3.1, 2026-12-05)."""
    import importlib.metadata
    import tomllib
    from pathlib import Path
    src = Path(__file__).resolve().parent.parent / "pyproject.toml"
    if src.is_file():
        return tomllib.loads(src.read_text(encoding="utf-8"))["project"]["version"]
    return importlib.metadata.version("kibo")
