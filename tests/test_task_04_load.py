"""Задание 4: загрузка NDJSON в Polars и обзор данных."""

from __future__ import annotations

import polars as pl
import pytest

from load import (
    EXPECTED_COLUMNS,
    describe,
    format_overview,
    load_news,
    missing_columns,
)


def test_load_sample(sample_path):
    df = load_news(sample_path)

    assert df.height == 10, "в фикстуре десять записей"
    assert list(df.columns) == list(EXPECTED_COLUMNS)
    assert df.schema["title_length"] == pl.Int64
    assert df.schema["source"] == pl.String


def test_load_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_news(tmp_path / "нет-такого.ndjson")


def test_load_directory(tmp_path, sample_path):
    """Каталог с несколькими файлами — обычный случай после нескольких запусков."""
    content = sample_path.read_text(encoding="utf-8")
    (tmp_path / "run1.ndjson").write_text(content, encoding="utf-8")
    (tmp_path / "run2.ndjson").write_text(content, encoding="utf-8")

    df = load_news(tmp_path)
    assert df.height == 20, "должны склеиться обе выгрузки"


def test_load_empty_directory(tmp_path):
    with pytest.raises(FileNotFoundError, match="нет файлов"):
        load_news(tmp_path)


def test_describe_counts_rows_and_types(sample_path):
    overview = describe(load_news(sample_path))

    assert overview.rows == 10
    assert overview.columns == 8
    assert overview.dtypes["title_length"] == "Int64"
    assert overview.dtypes["source"] == "String"


def test_describe_counts_empty_strings_as_missing(sample_path):
    """Сборщик пишет пустые строки, а не null — их тоже надо считать."""
    overview = describe(load_news(sample_path))

    assert overview.nulls["link"] == 0, "в NDJSON нет настоящих null"
    assert overview.empty_strings["link"] == 1, "одна новость без ссылки"
    assert overview.empty_strings["title"] == 1, "одна новость без заголовка"
    assert overview.empty_strings["published"] == 1, "у одной не разобрана дата"
    assert overview.empty_strings["category"] == 1, "у одной нет категории"
    assert overview.missing_total() == 4


def test_missing_columns_detects_absent(sample_path):
    df = load_news(sample_path)
    assert missing_columns(df) == []

    trimmed = df.drop("category")
    assert missing_columns(trimmed) == ["category"]


def test_format_overview_shows_head_and_info(sample_path):
    df = load_news(sample_path)
    text = format_overview(df, describe(df))

    assert "Первые 5 строк" in text
    assert "Базовая информация" in text
    assert "строк: 10" in text
    assert "колонок: 8" in text
    # Все колонки перечислены в таблице типов.
    for column in EXPECTED_COLUMNS:
        assert column in text


def test_format_overview_warns_about_missing_columns(sample_path):
    df = load_news(sample_path).drop("published")
    text = format_overview(df, describe(df))
    assert "нет ожидаемых колонок" in text
    assert "published" in text
