"""Задание 9: построение и сохранение графиков."""

from __future__ import annotations

import polars as pl
import pytest

from clean import clean_news
from load import load_news
from plots import (
    build_all,
    plot_news_per_source,
    plot_publications_per_hour,
    plot_title_length_histogram,
)


@pytest.fixture()
def clean_df(sample_path):
    df, _ = clean_news(load_news(sample_path))
    return df


def test_bar_chart_is_saved(clean_df, tmp_path):
    path = plot_news_per_source(clean_df, tmp_path)

    assert path.exists()
    assert path.suffix == ".png"
    assert path.stat().st_size > 1000, "картинка подозрительно маленькая"


def test_histogram_is_saved(clean_df, tmp_path):
    path = plot_title_length_histogram(clean_df, tmp_path)

    assert path.exists()
    assert path.stat().st_size > 1000


def test_hourly_chart_is_interactive_html(clean_df, tmp_path):
    path = plot_publications_per_hour(clean_df, tmp_path)

    assert path.exists()
    assert path.suffix == ".html"
    content = path.read_text(encoding="utf-8")
    assert "plotly" in content.lower()


def test_build_all_creates_three_files(clean_df, tmp_path):
    paths = build_all(clean_df, tmp_path)

    assert len(paths) == 3
    assert all(path.exists() for path in paths)
    assert len({path.name for path in paths}) == 3, "имена файлов должны различаться"


def test_output_directory_is_created(clean_df, tmp_path):
    target = tmp_path / "нет" / "такого" / "каталога"
    path = plot_news_per_source(clean_df, target)

    assert target.is_dir()
    assert path.exists()


def test_plots_handle_empty_data(clean_df, tmp_path):
    """Пустая выборка не должна ронять построение графиков."""
    empty = clean_df.clear()

    for path in build_all(empty, tmp_path):
        assert path.exists(), f"{path.name} не создан на пустых данных"


def test_histogram_handles_all_null_lengths(tmp_path):
    df = pl.DataFrame(
        {
            "source": ["Лента"],
            "title": ["Заголовок"],
            "link": ["https://x.example/1"],
            "category": ["Спорт"],
            "published": [None],
            "title_length": [None],
            "summary_length": [None],
            "fetched_at": [None],
        },
        schema={
            "source": pl.String,
            "title": pl.String,
            "link": pl.String,
            "category": pl.String,
            "published": pl.Datetime,
            "title_length": pl.Int32,
            "summary_length": pl.Int32,
            "fetched_at": pl.Datetime,
        },
    )
    path = plot_title_length_histogram(df, tmp_path)
    assert path.exists()
