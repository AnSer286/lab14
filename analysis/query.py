"""Задание 8: аналитический SQL-запрос к Parquet через DuckDB.

Один и тот же отчёт считается двумя способами — SQL в DuckDB и цепочкой
выражений Polars — и замеряется время выполнения. Результаты обязаны
совпадать, иначе сравнение производительности бессмысленно.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import duckdb
import polars as pl

# Параметры отчёта по умолчанию.
MIN_TITLE_LENGTH = 40
MIN_COUNT = 2
TOP_LIMIT = 20

# Фильтрация + группировка + сортировка, как требует задание.
SQL = """
SELECT
    source,
    category,
    COUNT(*)                        AS count,
    ROUND(AVG(title_length), 2)     AS avg_title_length,
    MAX(title_length)               AS max_title_length
FROM news
WHERE title_length >= ?
GROUP BY source, category
HAVING COUNT(*) >= ?
ORDER BY count DESC, source ASC, category ASC
LIMIT ?
"""


@dataclass(frozen=True)
class Timing:
    """Результат замера одного движка."""

    engine: str
    seconds: float
    rows: int


def run_duckdb(
    parquet_path: str | Path,
    min_title_length: int = MIN_TITLE_LENGTH,
    min_count: int = MIN_COUNT,
    limit: int = TOP_LIMIT,
) -> pl.DataFrame:
    """Выполнить отчёт средствами DuckDB."""
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"файл не найден: {path}")

    connection = duckdb.connect()
    try:
        # read_parquet не принимает связанный параметр с путём, поэтому файл
        # регистрируется как отношение, а параметризуются только фильтры.
        relation = connection.read_parquet(str(path))
        connection.register("news", relation)
        # .pl() отдаёт Polars напрямую. Через .arrow() пустой результат падал:
        # таблица без единого RecordBatch не даёт вывести схему.
        result = connection.execute(SQL, [min_title_length, min_count, limit]).pl()
    finally:
        connection.close()

    return result


def run_polars(
    parquet_path: str | Path,
    min_title_length: int = MIN_TITLE_LENGTH,
    min_count: int = MIN_COUNT,
    limit: int = TOP_LIMIT,
) -> pl.DataFrame:
    """Тот же отчёт средствами Polars."""
    path = Path(parquet_path)
    if not path.exists():
        raise FileNotFoundError(f"файл не найден: {path}")

    return (
        pl.read_parquet(path)
        .filter(pl.col("title_length") >= min_title_length)
        .group_by(["source", "category"])
        .agg(
            pl.len().alias("count"),
            pl.col("title_length").mean().round(2).alias("avg_title_length"),
            pl.col("title_length").max().alias("max_title_length"),
        )
        .filter(pl.col("count") >= min_count)
        .sort(["count", "source", "category"], descending=[True, False, False])
        .head(limit)
    )


def _measure(function, repeat: int, *args, **kwargs) -> tuple[float, pl.DataFrame]:
    """Лучшее из repeat измерений: так меньше влияет фоновая нагрузка.

    Первый прогон выполняется отдельно, чтобы результат был присвоен всегда —
    без assert, который вырезается ключом -O.
    """
    if repeat < 1:
        raise ValueError("число повторов должно быть не меньше единицы")

    started = time.perf_counter()
    result = function(*args, **kwargs)
    best = time.perf_counter() - started

    for _ in range(repeat - 1):
        started = time.perf_counter()
        result = function(*args, **kwargs)
        best = min(best, time.perf_counter() - started)

    return best, result


def compare_engines(
    parquet_path: str | Path,
    repeat: int = 5,
    **params: int,
) -> tuple[list[Timing], bool]:
    """Замерить оба движка и проверить, что отчёты совпали."""
    if repeat < 1:
        raise ValueError("число повторов должно быть не меньше единицы")

    duck_seconds, duck_result = _measure(run_duckdb, repeat, parquet_path, **params)
    polars_seconds, polars_result = _measure(run_polars, repeat, parquet_path, **params)

    # Приводим к одному порядку колонок и типов, иначе сравнение поймает
    # различие оформления, а не данных.
    normalised_duck = duck_result.select(polars_result.columns).with_columns(
        pl.col("count").cast(pl.UInt32),
        pl.col("max_title_length").cast(pl.Int32),
    )
    normalised_polars = polars_result.with_columns(
        pl.col("count").cast(pl.UInt32),
        pl.col("max_title_length").cast(pl.Int32),
    )
    same = normalised_duck.equals(normalised_polars)

    return (
        [
            Timing("duckdb", duck_seconds, duck_result.height),
            Timing("polars", polars_seconds, polars_result.height),
        ],
        same,
    )


def format_comparison(timings: list[Timing], same: bool) -> str:
    """Печатное сравнение производительности."""
    header = f"{'движок':<10}{'время, мс':>12}{'строк':>8}"
    lines = ["=== Сравнение производительности ===", header, "-" * len(header)]
    for timing in timings:
        lines.append(f"{timing.engine:<10}{timing.seconds * 1000:>12.2f}{timing.rows:>8}")

    fastest = min(timings, key=lambda item: item.seconds)
    slowest = max(timings, key=lambda item: item.seconds)
    if fastest.seconds > 0:
        ratio = slowest.seconds / fastest.seconds
        lines.append("")
        lines.append(f"быстрее: {fastest.engine} (в {ratio:.2f} раза)")

    lines.append(
        "результаты совпадают" if same else "ВНИМАНИЕ: результаты движков различаются"
    )
    return "\n".join(lines)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="SQL-анализ через DuckDB")
    parser.add_argument("parquet", nargs="?", default="data/news.parquet")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()

    report = run_duckdb(args.parquet)
    with pl.Config(tbl_rows=20, tbl_cols=6, fmt_str_lengths=30):
        print("=== Отчёт DuckDB ===")
        print(report)

    print()
    timings, same = compare_engines(args.parquet, repeat=args.repeat)
    print(format_comparison(timings, same))


if __name__ == "__main__":
    main()
