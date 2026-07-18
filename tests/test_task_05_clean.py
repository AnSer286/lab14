"""Задание 5: очистка и валидация данных."""

from __future__ import annotations

import polars as pl
import pytest

from clean import DEFAULT_CATEGORY, clean_news
from load import load_news


@pytest.fixture()
def cleaned(sample_path):
    return clean_news(load_news(sample_path))


def test_cleaning_removes_expected_rows(cleaned):
    df, report = cleaned

    assert report.initial_rows == 10
    assert df.height == 7
    assert report.final_rows == 7
    assert report.removed_total == 3


def test_each_removal_step_is_documented(cleaned):
    _, report = cleaned

    assert report.step("без ссылки").removed == 1
    assert report.step("без заголовка").removed == 1
    assert report.step("дубликаты").removed == 1
    # Шаги приведения типов ничего не удаляют.
    assert report.step("типы дат").removed == 0
    assert report.step("типы длин").removed == 0


def test_duplicates_removed_by_link(cleaned):
    df, _ = cleaned
    links = df["link"].to_list()

    assert len(links) == len(set(links)), "остались дубликаты по ссылке"
    assert "https://a.example/1" in links, "первая копия должна сохраниться"


def test_rows_without_link_or_title_are_dropped(cleaned):
    df, _ = cleaned

    assert df.filter(pl.col("link").is_null()).height == 0
    assert df.filter(pl.col("title").is_null()).height == 0
    assert "Новость без ссылки" not in df["title"].to_list()


def test_dates_are_converted(cleaned):
    df, _ = cleaned

    assert df.schema["published"] == pl.Datetime
    assert df.schema["fetched_at"] == pl.Datetime
    # У одной новости дата не разобрана — она обязана стать null, а не упасть.
    assert df["published"].null_count() == 1


def test_missing_category_is_filled(cleaned):
    df, _ = cleaned

    assert df["category"].null_count() == 0
    assert DEFAULT_CATEGORY in df["category"].to_list()


def test_lengths_are_int32(cleaned):
    df, _ = cleaned

    assert df.schema["title_length"] == pl.Int32
    assert df.schema["summary_length"] == pl.Int32


def test_cleaning_is_idempotent(cleaned):
    """Повторная очистка уже чистых данных ничего не должна менять."""
    df, _ = cleaned
    again, report = clean_news(df)

    assert again.height == df.height
    assert report.removed_total == 0
    assert again.equals(df)


def test_report_formats_all_steps(cleaned):
    _, report = cleaned
    text = report.format()

    assert "Очистка данных" in text
    assert "итого: 10 -> 7" in text
    for step in report.steps:
        assert step.name in text


def test_report_unknown_step_raises(cleaned):
    _, report = cleaned
    with pytest.raises(KeyError):
        report.step("такого шага нет")


def test_whitespace_is_trimmed():
    df = pl.DataFrame(
        {
            "source": ["  Лента  "],
            "title": ["  Заголовок  "],
            "link": ["  https://x.example/1  "],
            "category": ["  Спорт  "],
            "published": ["2026-07-18T10:00:00Z"],
            "title_length": [9],
            "summary_length": [10],
            "fetched_at": ["2026-07-19T09:00:00Z"],
        }
    )
    cleaned_df, _ = clean_news(df)

    assert cleaned_df["link"][0] == "https://x.example/1"
    assert cleaned_df["title"][0] == "Заголовок"
    assert cleaned_df["source"][0] == "Лента"


def test_whitespace_only_value_counts_as_missing():
    """Строка из одних пробелов после обрезки становится пустой, значит — null."""
    df = pl.DataFrame(
        {
            "source": ["Лента"],
            "title": ["Заголовок"],
            "link": ["   "],
            "category": ["Спорт"],
            "published": ["2026-07-18T10:00:00Z"],
            "title_length": [9],
            "summary_length": [10],
            "fetched_at": ["2026-07-19T09:00:00Z"],
        }
    )
    cleaned_df, report = clean_news(df)

    assert cleaned_df.height == 0
    assert report.step("без ссылки").removed == 1
