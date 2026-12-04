"""Vault tools: standalone scripts (stdlib, except index.py), also importable by the engine."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
