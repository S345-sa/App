"""Runtime configuration, read from the environment."""

from __future__ import annotations

import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, ""))
    except (TypeError, ValueError):
        return default


# Anthropic API — used to research an arbitrary model's preferred input format.
ANTHROPIC_API_KEY: str | None = os.environ.get("ANTHROPIC_API_KEY") or None

# Model used to *do* the research (not the model being researched). Opus 4.8 is
# the default per the Claude API guidance; override with RESEARCH_MODEL if needed.
RESEARCH_MODEL: str = os.environ.get("RESEARCH_MODEL", "claude-opus-4-8")

# Whether the research call is allowed to use the web_search server tool.
ENABLE_WEB_SEARCH: bool = os.environ.get("ENABLE_WEB_SEARCH", "1").strip() not in ("0", "false", "no", "")

# Upload ceiling (200-500 page documents are comfortably under this).
MAX_UPLOAD_BYTES: int = _int("MAX_UPLOAD_BYTES", 200 * 1024 * 1024)

# Where to cache model research + stage converted downloads.
DATA_DIR: Path = Path(os.environ.get("APP_DATA_DIR", str(Path.home() / ".doc2ai")))
CACHE_FILE: Path = DATA_DIR / "model_format_cache.json"
DOWNLOAD_DIR: Path = DATA_DIR / "downloads"

# How long a research result stays fresh before we re-check (seconds).
RESEARCH_TTL_SECONDS: int = _int("RESEARCH_TTL_SECONDS", 60 * 60 * 24 * 30)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
