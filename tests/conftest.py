"""Test isolation: point the data/cache dirs at a temp folder and reset caches."""

import pytest

from app import config, model_research


@pytest.fixture(autouse=True)
def isolate_state(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "CACHE_FILE", data / "model_format_cache.json")
    monkeypatch.setattr(config, "DOWNLOAD_DIR", data / "downloads")
    # Force fallback (no live key) unless a test injects its own researcher.
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", None)
    model_research._mem_cache = None
    yield
    model_research._mem_cache = None
