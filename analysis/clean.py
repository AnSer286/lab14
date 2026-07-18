"""Задание 5: очистка и валидация собранных новостей.

Каждый шаг документирован и попадает в отчёт: видно, сколько строк он убрал
и почему. Порядок шагов важен — сначала приводим значения к единому виду,
потом отбрасываем непригодные записи, и только затем дедуплицируем.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import polars as pl

# Формат даты, в котором сборщик пишет published и fetched_at.
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Чем заполняем отсутствующую категорию.
DEFAULT_CATEGORY = "без категории"

TEXT_COLUMNS = ("source", "title", "link", "category", "published", "fetched_at")


@dataclass
class Step:
    """Один шаг очистки."""

    name: str
    description: str
    rows_before: int
    rows_after: int

    @property
    def removed(self) -> int:
        return self.rows_before - self.rows_after


@dataclass
class CleaningReport:
    """Протокол очистки: что делали и сколько строк это стоило."""

    steps: list[Step] = field(default_factory=list)

    @property
    def initial_rows(self) -> int:
        return self.steps[0].rows_before if self.steps else 0

    @property
    def final_rows(self) -> int:
        return self.steps[-1].rows_after if self.steps else 0

    @property
    def removed_total(self) -> int:
        return self.initial_rows - self.final_rows

    def step(self, name: str) -> Step:
        """Найти шаг по имени (удобно в тестах)."""
        for item in self.steps:
            if item.name == name:
                return item
        raise KeyError(f"шага {name!r} нет в отчёте")

    def format(self) -> str:
        header = f"{'шаг':<24}{'было':>8}{'стало':>8}{'убрано':>9}  описание"
        lines = ["=== Очистка данных ===", header, "-" * (len(header) + 20)]
        for item in self.steps:
            lines.append(
                f"{item.name:<24}{item.rows_before:>8}{item.rows_after:>8}"
                f"{item.removed:>9}  {item.description}"
            )
        lines.append("-" * (len(header) + 20))
        lines.append(
            f"итого: {self.initial_rows} -> {self.final_rows} "
            f"(убрано {self.removed_total})"
        )
        return "\n".join(lines)


def _string_columns(frame: pl.DataFrame, candidates: tuple[str, ...]) -> list[str]:
    """Из перечисленных колонок оставить те, что есть и действительно строковые.

    Без этой проверки повторная очистка падала: после первого прохода даты уже
    имеют тип datetime, а строковые операции к ним неприменимы.
    """
    return [
        column
        for column in candidates
        if column in frame.columns and frame.schema[column] == pl.String
    ]


def _apply(
    df: pl.DataFrame,
    report: CleaningReport,
    name: str,
    description: str,
    operation: Callable[[pl.DataFrame], pl.DataFrame],
) -> pl.DataFrame:
    """Выполнить шаг и записать его в отчёт."""
    before = df.height
    result = operation(df)
    report.steps.append(Step(name, description, before, result.height))
    return result


def clean_news(df: pl.DataFrame) -> tuple[pl.DataFrame, CleaningReport]:
    """Очистить датафрейм и вернуть его вместе с протоколом очистки."""
    report = CleaningReport()

    # Шаг 1. Пробелы по краям текстовых полей мешают и сравнению, и дедупликации.
    df = _apply(
        df, report, "обрезка пробелов",
        "убраны пробелы по краям текстовых полей",
        lambda frame: frame.with_columns(
            [
                pl.col(column).str.strip_chars()
                for column in _string_columns(frame, TEXT_COLUMNS)
            ]
        ),
    )

    # Шаг 2. Сборщик пишет пустые строки; переводим их в null, иначе Polars
    # считает такие значения заполненными.
    df = _apply(
        df, report, "пустые строки в null",
        "пустые строки заменены на null",
        lambda frame: frame.with_columns(
            [
                pl.when(pl.col(column) == "")
                .then(None)
                .otherwise(pl.col(column))
                .alias(column)
                for column in _string_columns(frame, TEXT_COLUMNS)
            ]
        ),
    )

    # Шаг 3. Без ссылки новость нельзя ни открыть, ни дедуплицировать.
    df = _apply(
        df, report, "без ссылки",
        "удалены записи без ссылки",
        lambda frame: frame.drop_nulls(subset=["link"]),
    )

    # Шаг 4. Без заголовка запись бесполезна для анализа.
    df = _apply(
        df, report, "без заголовка",
        "удалены записи без заголовка",
        lambda frame: frame.drop_nulls(subset=["title"]),
    )

    # Шаг 5. Одна новость попадает в несколько выгрузок — ссылка уникальна.
    df = _apply(
        df, report, "дубликаты",
        "оставлена первая запись для каждой ссылки",
        lambda frame: frame.unique(subset=["link"], keep="first", maintain_order=True),
    )

    # Шаг 6. Строку с датой превращаем в тип datetime; неразобранное станет null.
    df = _apply(
        df, report, "типы дат",
        "published и fetched_at приведены к datetime",
        lambda frame: frame.with_columns(
            [
                pl.col(column)
                .str.strptime(pl.Datetime, format=TIMESTAMP_FORMAT, strict=False)
                .alias(column)
                for column in _string_columns(frame, ("published", "fetched_at"))
            ]
        ),
    )

    # Шаг 7. Отсутствующая категория — не повод терять новость.
    df = _apply(
        df, report, "категория по умолчанию",
        f"пустая категория заполнена значением {DEFAULT_CATEGORY!r}",
        lambda frame: frame.with_columns(
            pl.col("category").fill_null(DEFAULT_CATEGORY)
        ),
    )

    # Шаг 8. Длины неотрицательны и заведомо влезают в Int32.
    df = _apply(
        df, report, "типы длин",
        "title_length и summary_length приведены к Int32",
        lambda frame: frame.with_columns(
            [
                pl.col(column).cast(pl.Int32)
                for column in ("title_length", "summary_length")
                if column in frame.columns
            ]
        ),
    )

    return df, report


def main() -> None:
    import argparse

    from load import load_news

    parser = argparse.ArgumentParser(description="Очистка новостей")
    parser.add_argument("path", nargs="?", default="data/news.ndjson")
    args = parser.parse_args()

    df, report = clean_news(load_news(args.path))
    print(report.format())
    print()
    print(f"после очистки строк: {df.height}")


if __name__ == "__main__":
    main()
