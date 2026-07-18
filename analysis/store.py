"""Задание 7: сохранение очищенных данных в Parquet."""

from __future__ import annotations

from pathlib import Path

import polars as pl

# zstd даёт заметно меньший файл при сопоставимой скорости чтения.
DEFAULT_COMPRESSION = "zstd"


def save_parquet(
    df: pl.DataFrame,
    path: str | Path,
    compression: str = DEFAULT_COMPRESSION,
) -> Path:
    """Сохранить датафрейм в один Parquet-файл.

    Каталог создаётся при необходимости.
    """
    path = Path(path)
    if path.parent != Path(""):
        path.parent.mkdir(parents=True, exist_ok=True)

    df.write_parquet(path, compression=compression)
    return path


def load_parquet(path: str | Path) -> pl.DataFrame:
    """Прочитать Parquet обратно.

    Raises:
        FileNotFoundError: файла нет.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"файл не найден: {path}")
    return pl.read_parquet(path)


def compression_gain(ndjson_path: str | Path, parquet_path: str | Path) -> float:
    """Во сколько раз Parquet компактнее исходного NDJSON."""
    ndjson_size = Path(ndjson_path).stat().st_size
    parquet_size = Path(parquet_path).stat().st_size
    if parquet_size == 0:
        return float("inf")
    return ndjson_size / parquet_size


def main() -> None:
    import argparse

    from clean import clean_news
    from load import load_news

    parser = argparse.ArgumentParser(description="Сохранение новостей в Parquet")
    parser.add_argument("path", nargs="?", default="data/news.ndjson")
    parser.add_argument("--out", default="data/news.parquet")
    args = parser.parse_args()

    df, _ = clean_news(load_news(args.path))
    target = save_parquet(df, args.out)

    print(f"сохранено строк: {df.height} -> {target}")
    print(f"NDJSON компактнее в Parquet в {compression_gain(args.path, target):.1f} раза")


if __name__ == "__main__":
    main()
