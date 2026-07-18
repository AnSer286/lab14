"""Задание 6: агрегационный анализ новостей.

Группировка по ключевому полю (источник или категория) со всеми пятью
требуемыми агрегатами: COUNT, AVG, MIN, MAX, SUM.
"""

from __future__ import annotations

import polars as pl

# По каким полям осмысленно группировать новости.
GROUPING_COLUMNS = ("source", "category")


def aggregate_by(df: pl.DataFrame, column: str = "source") -> pl.DataFrame:
    """Сгруппировать новости и посчитать агрегаты.

    Args:
        df: очищенный датафрейм.
        column: поле группировки, обычно ``source`` или ``category``.

    Returns:
        Датафрейм: количество новостей, средняя, минимальная и максимальная
        длина заголовка, суммарная длина описаний.

    Raises:
        ValueError: такого поля в данных нет.
    """
    if column not in df.columns:
        raise ValueError(
            f"нет колонки {column!r}; доступны: {', '.join(df.columns)}"
        )

    return (
        df.group_by(column)
        .agg(
            pl.len().alias("count"),
            pl.col("title_length").mean().round(2).alias("avg_title_length"),
            pl.col("title_length").min().alias("min_title_length"),
            pl.col("title_length").max().alias("max_title_length"),
            pl.col("summary_length").sum().alias("sum_summary_length"),
        )
        # Сортировка по количеству, при равенстве — по имени, чтобы результат
        # не зависел от порядка обхода групп.
        .sort(["count", column], descending=[True, False])
    )


def format_table(df: pl.DataFrame, title: str) -> str:
    """Печатное представление таблицы агрегатов."""
    lines = [f"=== {title} ==="]
    with pl.Config(
        tbl_rows=20,
        tbl_cols=len(df.columns),
        fmt_str_lengths=40,
        tbl_hide_dataframe_shape=True,
    ):
        lines.append(str(df))
    return "\n".join(lines)


def main() -> None:
    import argparse

    from clean import clean_news
    from load import load_news

    parser = argparse.ArgumentParser(description="Агрегация новостей")
    parser.add_argument("path", nargs="?", default="data/news.ndjson")
    parser.add_argument("--by", default="source", choices=list(GROUPING_COLUMNS))
    args = parser.parse_args()

    df, _ = clean_news(load_news(args.path))
    table = aggregate_by(df, args.by)
    print(format_table(table, f"Агрегация по полю {args.by}"))


if __name__ == "__main__":
    main()
