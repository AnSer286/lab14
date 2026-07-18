"""Задание 9: визуализация результатов конвейера.

Три графика: распределение новостей по источникам, гистограмма длин
заголовков и активность по часам публикации.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

# Неинтерактивный бэкенд: скрипт запускается без графической сессии.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (импорт после выбора бэкенда)
import plotly.express as px  # noqa: E402
import polars as pl  # noqa: E402

# Шрифт по умолчанию в matplotlib содержит кириллицу.
plt.rcParams["font.family"] = "DejaVu Sans"

DEFAULT_OUTPUT_DIR = Path("data/plots")


def _prepare_dir(output_dir: str | Path) -> Path:
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def plot_news_per_source(df: pl.DataFrame, output_dir: str | Path = DEFAULT_OUTPUT_DIR) -> Path:
    """Столбчатая диаграмма: сколько новостей дал каждый источник."""
    target_dir = _prepare_dir(output_dir)
    counts = (
        df.group_by("source")
        .agg(pl.len().alias("count"))
        .sort("count", descending=True)
    )

    figure, axes = plt.subplots(figsize=(10, 5))
    try:
        # Длинные названия лент переносим, иначе подписи наезжают друг на друга.
        labels = [
            name if len(name) <= 24 else name[:22] + "…"
            for name in counts["source"].to_list()
        ]
        axes.bar(labels, counts["count"].to_list(), color="#4C72B0")
        axes.set_title("Количество новостей по источникам")
        axes.set_xlabel("источник")
        axes.set_ylabel("новостей")
        axes.grid(axis="y", alpha=0.3)
        for index, value in enumerate(counts["count"].to_list()):
            axes.text(index, value, str(value), ha="center", va="bottom")
        figure.tight_layout()

        path = target_dir / "news_per_source.png"
        figure.savefig(path, dpi=120)
    finally:
        # Без закрытия фигуры matplotlib копит их в памяти и предупреждает.
        plt.close(figure)
    return path


def plot_title_length_histogram(
    df: pl.DataFrame, output_dir: str | Path = DEFAULT_OUTPUT_DIR
) -> Path:
    """Гистограмма распределения длины заголовков."""
    target_dir = _prepare_dir(output_dir)
    lengths = df["title_length"].drop_nulls().to_list()

    figure, axes = plt.subplots(figsize=(10, 5))
    try:
        axes.hist(lengths, bins=20, color="#DD8452", edgecolor="white")
        axes.set_title("Распределение длины заголовков")
        axes.set_xlabel("символов в заголовке")
        axes.set_ylabel("новостей")
        axes.grid(axis="y", alpha=0.3)
        if lengths:
            mean_value = sum(lengths) / len(lengths)
            axes.axvline(
                mean_value, color="#C44E52", linestyle="--",
                label=f"среднее: {mean_value:.1f}",
            )
            axes.legend()
        figure.tight_layout()

        path = target_dir / "title_length_hist.png"
        figure.savefig(path, dpi=120)
    finally:
        plt.close(figure)
    return path


def plot_publications_per_hour(
    df: pl.DataFrame, output_dir: str | Path = DEFAULT_OUTPUT_DIR
) -> Path:
    """Интерактивный график активности публикаций по часам (Plotly)."""
    target_dir = _prepare_dir(output_dir)

    hourly = (
        df.drop_nulls("published")
        .with_columns(pl.col("published").dt.hour().alias("hour"))
        .group_by(["source", "hour"])
        .agg(pl.len().alias("count"))
        .sort(["hour", "source"])
    )

    figure = px.bar(
        hourly.to_pandas(),
        x="hour",
        y="count",
        color="source",
        title="Публикации по часам (UTC)",
        labels={"hour": "час", "count": "новостей", "source": "источник"},
    )
    path = target_dir / "publications_per_hour.html"
    figure.write_html(path, include_plotlyjs="cdn")
    return path


def build_all(df: pl.DataFrame, output_dir: str | Path = DEFAULT_OUTPUT_DIR) -> list[Path]:
    """Построить все графики и вернуть пути к файлам."""
    return [
        plot_news_per_source(df, output_dir),
        plot_title_length_histogram(df, output_dir),
        plot_publications_per_hour(df, output_dir),
    ]


def main() -> None:
    import argparse

    from clean import clean_news
    from load import load_news

    parser = argparse.ArgumentParser(description="Графики по собранным новостям")
    parser.add_argument("path", nargs="?", default="data/news.ndjson")
    parser.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args()

    df, _ = clean_news(load_news(args.path))
    for path in build_all(df, args.out):
        print(f"сохранено: {path}")


if __name__ == "__main__":
    main()
