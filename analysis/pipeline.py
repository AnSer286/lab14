"""Сквозной прогон конвейера: NDJSON -> Polars -> Parquet -> DuckDB -> графики.

Собирает вместе задания 4–9 и печатает отчёт по каждому этапу.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from aggregate import aggregate_by, format_table
from clean import clean_news
from load import describe, format_overview, load_news
from plots import build_all
from query import compare_engines, format_comparison, run_duckdb
from store import compression_gain, save_parquet


def run(
    source_path: str | Path,
    parquet_path: str | Path,
    plots_dir: str | Path,
    repeat: int = 5,
) -> None:
    """Прогнать конвейер целиком."""
    source_path = Path(source_path)

    print("### Задание 4. Загрузка данных\n")
    raw = load_news(source_path)
    print(format_overview(raw, describe(raw)))

    print("\n\n### Задание 5. Очистка и валидация\n")
    clean, report = clean_news(raw)
    print(report.format())

    print("\n\n### Задание 6. Агрегация\n")
    print(format_table(aggregate_by(clean, "source"), "По источникам"))
    print()
    print(format_table(aggregate_by(clean, "category").head(10), "По категориям (топ-10)"))

    print("\n\n### Задание 7. Сохранение в Parquet\n")
    parquet = save_parquet(clean, parquet_path)
    print(f"строк сохранено: {clean.height} -> {parquet}")
    print(f"компактнее исходного NDJSON в {compression_gain(source_path, parquet):.1f} раза")

    print("\n\n### Задание 8. SQL-анализ через DuckDB\n")
    print(run_duckdb(parquet))
    print()
    timings, same = compare_engines(parquet, repeat=repeat)
    print(format_comparison(timings, same))

    print("\n\n### Задание 9. Графики\n")
    for path in build_all(clean, plots_dir):
        print(f"сохранено: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Сквозной прогон конвейера")
    parser.add_argument("path", nargs="?", default="data/news.ndjson",
                        help="NDJSON от сборщика (файл или каталог)")
    parser.add_argument("--parquet", default="data/news.parquet")
    parser.add_argument("--plots", default="data/plots")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()

    run(args.path, args.parquet, args.plots, args.repeat)


if __name__ == "__main__":
    main()
