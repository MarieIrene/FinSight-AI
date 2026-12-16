"""Load project configuration and resolve paths relative to the project root."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "configs" / "model_config.json"


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def project_path(key: str) -> Path:
    """Return an absolute path for an entry of the ``paths`` config section."""
    return PROJECT_ROOT / load_config()["paths"][key]
