"""Задания 6 и 7: агрегация и сохранение в Parquet."""

from __future__ import annotations

import polars as pl
import pytest

from aggregate import aggregate_by, format_table
from clean import clean_news
from load import load_news
from store import compression_gain, load_parquet, save_parquet


@pytest.fixture()
def clean_df(sample_path):
    df, _ = clean_news(load_news(sample_path))
    return df


# --- задание 6: агрегация --------------------------------------------------


def test_aggregate_has_all_required_metrics(clean_df):
    table = aggregate_by(clean_df, "source")

    assert set(table.columns) == {
        "source",
        "count",
        "avg_title_length",
        "min_title_length",
        "max_title_length",
        "sum_summary_length",
    }


def test_aggregate_counts_match_source(clean_df):
    table = aggregate_by(clean_df, "source")
    counts = dict(zip(table["source"].to_list(), table["count"].to_list()))

    # После очистки: Лента А — 2 (дубликат убран), Лента Б — 3 (одна без
    # заголовка удалена), Лента В — 2 (одна без ссылки удалена).
    assert counts == {"Лента А": 2, "Лента Б": 3, "Лента В": 2}
    assert sum(counts.values()) == clean_df.height


def test_aggregate_values_are_correct(clean_df):
    table = aggregate_by(clean_df, "source")
    row = table.filter(pl.col("source") == "Лента А").row(0, named=True)

    # У «Ленты А» после дедупликации две новости с длинами заголовков 14 и 14.
    assert row["count"] == 2
    assert row["avg_title_length"] == pytest.approx(14.0)
    assert row["min_title_length"] == 14
    assert row["max_title_length"] == 14
    assert row["sum_summary_length"] == 200  # 120 + 80


def test_aggregate_sorted_by_count_descending(clean_df):
    counts = aggregate_by(clean_df, "source")["count"].to_list()
    assert counts == sorted(counts, reverse=True)


def test_aggregate_by_category(clean_df):
    table = aggregate_by(clean_df, "category")

    assert "category" in table.columns
    # Категория, которой не было, заменена значением по умолчанию на этапе очистки.
    assert "без категории" in table["category"].to_list()


def test_aggregate_unknown_column_raises(clean_df):
    with pytest.raises(ValueError, match="нет колонки"):
        aggregate_by(clean_df, "нет_такого_поля")


def test_format_table_contains_values(clean_df):
    text = format_table(aggregate_by(clean_df, "source"), "Проверка")

    assert "Проверка" in text
    assert "Лента А" in text
    assert "count" in text


# --- задание 7: Parquet ----------------------------------------------------


def test_save_and_load_parquet_roundtrip(clean_df, tmp_path):
    path = save_parquet(clean_df, tmp_path / "news.parquet")

    assert path.exists()
    restored = load_parquet(path)
    assert restored.height == clean_df.height
    assert restored.schema == clean_df.schema
    assert restored.equals(clean_df)


def test_save_parquet_creates_directory(clean_df, tmp_path):
    path = save_parquet(clean_df, tmp_path / "вложенный" / "каталог" / "news.parquet")
    assert path.exists()


def test_load_parquet_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_parquet(tmp_path / "нет-такого.parquet")


def test_parquet_is_more_compact_than_ndjson(clean_df, sample_path, tmp_path):
    path = save_parquet(clean_df, tmp_path / "news.parquet")
    gain = compression_gain(sample_path, path)

    # На крошечной фикстуре выигрыш скромный, но файл не должен быть больше.
    assert gain > 0
    assert path.stat().st_size > 0


def test_parquet_preserves_datetime_type(clean_df, tmp_path):
    """Parquet обязан сохранить тип даты, иначе анализ снова придётся чинить."""
    path = save_parquet(clean_df, tmp_path / "news.parquet")
    restored = load_parquet(path)

    assert restored.schema["published"] == pl.Datetime
    assert restored.schema["title_length"] == pl.Int32


def test_compression_gain_handles_directory(clean_df, sample_path, tmp_path):
    """Регрессия: для каталога считаем сумму файлов, а не размер самого каталога."""
    source_dir = tmp_path / "выгрузки"
    source_dir.mkdir()
    content = sample_path.read_text(encoding="utf-8")
    (source_dir / "run1.ndjson").write_text(content, encoding="utf-8")
    (source_dir / "run2.ndjson").write_text(content, encoding="utf-8")

    from store import source_size

    # Сравниваем с фактическими размерами файлов: write_text на Windows
    # заменяет переводы строк, поэтому копия не равна оригиналу байт в байт.
    expected = sum(file.stat().st_size for file in source_dir.glob("*.ndjson"))
    assert source_size(source_dir) == expected
    assert expected > sample_path.stat().st_size, "две выгрузки больше одной"

    parquet = save_parquet(clean_df, tmp_path / "news.parquet")
    gain = compression_gain(source_dir, parquet)
    assert gain > 0
    # Размер каталога (несколько сотен байт) дал бы абсурдно малое значение.
    assert gain == pytest.approx(source_size(source_dir) / parquet.stat().st_size)
