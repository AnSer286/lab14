"""Задание 4: загрузка собранных новостей в Polars и базовый обзор данных."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import polars as pl

# Колонки, которые сборщик обязан класть в каждую запись.
EXPECTED_COLUMNS = (
    "source",
    "title",
    "link",
    "category",
    "published",
    "title_length",
    "summary_length",
    "fetched_at",
)

# Текстовые поля, где пустая строка означает «значение отсутствует».
TEXT_COLUMNS = ("source", "title", "link", "category", "published", "fetched_at")


@dataclass(frozen=True)
class Overview:
    """Базовая информация о датафрейме."""

    rows: int
    columns: int
    dtypes: dict[str, str]
    nulls: dict[str, int]
    empty_strings: dict[str, int]

    def missing_total(self) -> int:
        """Сколько всего пропусков — с учётом пустых строк."""
        return sum(self.nulls.values()) + sum(self.empty_strings.values())


def load_news(path: str | Path) -> pl.DataFrame:
    """Загрузить NDJSON в DataFrame.

    ``path`` — файл или каталог. Каталог удобен, когда сборщик отработал
    несколько раз и файлов стало много.

    Raises:
        FileNotFoundError: пути не существует или в каталоге нет NDJSON-файлов.
    """
    path = Path(path)

    if path.is_dir():
        files = sorted(path.glob("*.ndjson"))
        if not files:
            raise FileNotFoundError(f"в каталоге {path} нет файлов *.ndjson")
        frames = [pl.read_ndjson(file) for file in files]
        return pl.concat(frames, how="vertical_relaxed")

    if not path.exists():
        raise FileNotFoundError(f"файл не найден: {path}")

    return pl.read_ndjson(path)


def describe(df: pl.DataFrame) -> Overview:
    """Собрать сведения о типах, размере и пропусках."""
    nulls = {name: int(count) for name, count in zip(df.columns, df.null_count().row(0))}

    empty_strings: dict[str, int] = {}
    for column in TEXT_COLUMNS:
        if column in df.columns:
            # Пустая строка — это тоже пропуск, просто записанный иначе.
            empty_strings[column] = int(
                df.select(
                    (pl.col(column).fill_null("").str.strip_chars() == "").sum()
                ).item()
            )

    return Overview(
        rows=df.height,
        columns=df.width,
        dtypes={name: str(dtype) for name, dtype in zip(df.columns, df.dtypes)},
        nulls=nulls,
        empty_strings=empty_strings,
    )


def missing_columns(df: pl.DataFrame) -> list[str]:
    """Какие ожидаемые колонки отсутствуют в данных."""
    return [column for column in EXPECTED_COLUMNS if column not in df.columns]


def format_overview(df: pl.DataFrame, overview: Overview) -> str:
    """Человекочитаемый отчёт: первые пять строк и базовая информация."""
    lines: list[str] = []
    lines.append("=== Первые 5 строк ===")
    with pl.Config(tbl_rows=5, fmt_str_lengths=40, tbl_cols=len(df.columns)):
        lines.append(str(df.head(5)))

    lines.append("")
    lines.append("=== Базовая информация ===")
    lines.append(f"строк: {overview.rows}")
    lines.append(f"колонок: {overview.columns}")

    lines.append("")
    lines.append(f"{'колонка':<16}{'тип':<12}{'null':>8}{'пустых строк':>16}")
    lines.append("-" * 52)
    for column, dtype in overview.dtypes.items():
        nulls = overview.nulls.get(column, 0)
        empty = overview.empty_strings.get(column, 0)
        empty_text = str(empty) if column in overview.empty_strings else "—"
        lines.append(f"{column:<16}{dtype:<12}{nulls:>8}{empty_text:>16}")

    absent = missing_columns(df)
    if absent:
        lines.append("")
        lines.append(f"ВНИМАНИЕ: нет ожидаемых колонок: {', '.join(absent)}")

    return "\n".join(lines)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Загрузка новостей в Polars")
    parser.add_argument("path", nargs="?", default="data/news.ndjson",
                        help="файл или каталог с NDJSON")
    args = parser.parse_args()

    df = load_news(args.path)
    print(format_overview(df, describe(df)))


if __name__ == "__main__":
    main()
