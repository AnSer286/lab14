"""Общие фикстуры тестов ЛР 14."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def sample_path() -> Path:
    """Детерминированная выгрузка новостей с намеренными дефектами."""
    return ROOT / "testdata" / "news_sample.ndjson"
