"""Полный перезапуск пайплайна: Raw -> Staging -> Mart -> результаты."""

from __future__ import annotations

import time
from pathlib import Path

from experiment_lab.analysis import calculate, save_result
from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.db import connect
from experiment_lab.load_raw import load_raw

SQL_DIR = Path(__file__).resolve().parent / "sql"
STAGING_SQL = SQL_DIR / "staging.sql"
MART_SQL = SQL_DIR / "mart.sql"


def run_sql_file(path: Path) -> None:
    """Выполняет SQL-файл целиком: без параметров psycopg отправляет его одним запросом."""
    sql_text = path.read_text(encoding="utf-8")
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(sql_text)


def run_pipeline(config: ExperimentConfig) -> int:
    """Пересобирает все слои и возвращает result_id последнего расчёта."""
    started = time.monotonic()

    counts = load_raw(config)
    print(
        f"[1/4] Raw: users={counts['raw_users']}, assignments={counts['raw_assignments']}, "
        f"events={counts['raw_events']}"
    )

    run_sql_file(STAGING_SQL)
    print("[2/4] Staging пересобран")

    run_sql_file(MART_SQL)
    print("[3/4] Mart пересобран")

    stats = calculate(config)
    result_id = save_result(config, stats)
    verdict = "значимо" if stats.p_value < stats.alpha else "не значимо"
    print(f"[4/4] Результат: result_id={result_id}, p-value={stats.p_value:.6f} ({verdict})")

    print(f"Готово за {time.monotonic() - started:.1f} с")
    return result_id


def main() -> None:
    """Запуск всего пайплайна: python -m experiment_lab.pipeline"""
    config = load_config()
    run_pipeline(config)


if __name__ == "__main__":
    main()
