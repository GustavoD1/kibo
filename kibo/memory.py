"""Free-memory check on macOS (vm_stat), used to pick a model profile."""

from __future__ import annotations

import re
import subprocess


def available_gb() -> float:
    """Memory macOS can hand out now without swapping: free + inactive + speculative + purgeable pages."""
    out = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout
    page = int(re.search(r"page size of (\d+)", out).group(1))
    pages = {k.strip().lower(): int(v.strip().rstrip(".")) for k, v in
             (line.split(":", 1) for line in out.splitlines()[1:] if ":" in line)
             if v.strip().rstrip(".").isdigit()}
    keys = ("pages free", "pages inactive", "pages speculative", "pages purgeable")
    return sum(pages.get(k, 0) for k in keys) * page / 1e9
