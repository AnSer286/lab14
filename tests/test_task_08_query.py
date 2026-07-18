"""Задание 8: SQL-анализ через DuckDB и сравнение с Polars."""

from __future__ import annotations

import polars as pl
import pytest

from clean import clean_news
from load import load_news
from query import compare_engines, format_comparison, run_duckdb, run_polars
from store import save_parquet


@pytest.fixture()
def parquet_path(sample_path, tmp_path):
    df, _ = clean_news(load_news(sample_path))
    return save_parquet(df, tmp_path / "news.parquet")


def test_duckdb_report_structure(parquet_path):
    report = run_duckdb(parquet_path, min_title_length=0, min_count=1)

    assert set(report.columns) == {
        "source",
        "category",
        "count",
        "avg_title_length",
        "max_title_length",
    }
    assert report.height > 0


def test_engines_agree(parquet_path):
    """Главная проверка: сравнивать скорость можно только одинаковых отчётов."""
    duck = run_duckdb(parquet_path, min_title_length=0, min_count=1)
    polars_result = run_polars(parquet_path, min_title_length=0, min_count=1)

    assert duck.height == polars_result.height
    duck_rows = duck.select(polars_result.columns).rows()
    assert duck_rows == polars_result.rows()


def test_filter_is_applied(parquet_path):
    """WHERE обязан отсекать короткие заголовки."""
    everything = run_duckdb(parquet_path, min_title_length=0, min_count=1)
    filtered = run_duckdb(parquet_path, min_title_length=15, min_count=1)

    assert filtered.height <= everything.height
    assert filtered["max_title_length"].min() >= 15


def test_having_is_applied(parquet_path):
    """HAVING обязан отсекать маленькие группы."""
    report = run_duckdb(parquet_path, min_title_length=0, min_count=2)
    assert all(count >= 2 for count in report["count"].to_list())


def test_limit_is_applied(parquet_path):
    report = run_duckdb(parquet_path, min_title_length=0, min_count=1, limit=2)
    assert report.height <= 2


def test_sorted_by_count_descending(parquet_path):
    counts = run_duckdb(parquet_path, min_title_length=0, min_count=1)["count"].to_list()
    assert counts == sorted(counts, reverse=True)


def test_missing_parquet_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_duckdb(tmp_path / "нет-такого.parquet")
    with pytest.raises(FileNotFoundError):
        run_polars(tmp_path / "нет-такого.parquet")


def test_compare_engines_reports_both(parquet_path):
    timings, same = compare_engines(
        parquet_path, repeat=2, min_title_length=0, min_count=1
    )

    assert {timing.engine for timing in timings} == {"duckdb", "polars"}
    assert all(timing.seconds > 0 for timing in timings)
    assert all(timing.rows > 0 for timing in timings)
    assert same is True, "движки должны давать одинаковый отчёт"


def test_compare_engines_rejects_zero_repeats(parquet_path):
    with pytest.raises(ValueError, match="не меньше единицы"):
        compare_engines(parquet_path, repeat=0)


def test_format_comparison_text(parquet_path):
    timings, same = compare_engines(
        parquet_path, repeat=1, min_title_length=0, min_count=1
    )
    text = format_comparison(timings, same)

    assert "duckdb" in text
    assert "polars" in text
    assert "быстрее" in text
    assert "результаты совпадают" in text


def test_empty_result_is_not_an_error(parquet_path):
    """Слишком строгий фильтр даёт пустой отчёт, а не исключение."""
    report = run_duckdb(parquet_path, min_title_length=10_000, min_count=1)
    assert report.height == 0
    assert isinstance(report, pl.DataFrame)
