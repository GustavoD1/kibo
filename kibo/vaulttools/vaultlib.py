"""Shared helpers for Kibo vault tools. Standard library only. Never touches privado/."""

from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from lint import EXCLUDED_DIRS, SECRET_PATTERNS, is_excluded, md_files, norm, parse_frontmatter  # noqa: F401

from vaultpath import find_vault  # noqa: E402

VAULT = find_vault()
TIMEZONE = os.environ.get("KIBO_TZ", "")  # e.g. "Europe/Madrid"; empty = the system timezone


def now() -> datetime:
    """Current time in the owner's timezone (falls back to local time)."""
    if not TIMEZONE:
        return datetime.now().astimezone()
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(TIMEZONE))
    except Exception:  # zoneinfo data missing
        return datetime.now().astimezone()


def today_str() -> str:
    return now().strftime("%Y-%m-%d")


def fold(text: str) -> str:
    """Lowercase and strip accents, for matching and slugs."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")
    return slug[:max_len].rstrip("-") or "untitled"


def find_secret(text: str) -> str | None:
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(text):
            return label
    return None

