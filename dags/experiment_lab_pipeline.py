"""DAG: пересборка данных эксперимента и расчёт статистики."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow.sdk import dag, task

from experiment_lab.analysis import calculate, save_result
from experiment_lab.checks import ensure_passed, run_mart_checks, run_raw_checks
from experiment_lab.config import load_config
from experiment_lab.load_raw import load_raw
from experiment_lab.pipeline import MART_SQL, STAGING_SQL, run_sql_file


@dag(
    dag_id="experiment_lab_pipeline",
    description="Raw -> Staging -> Mart -> статистика: полная пересборка данных",
    schedule=None,
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["experiment-lab"],
    default_args={"retries": 2, "retry_delay": timedelta(seconds=15)},
)
def experiment_lab_pipeline() -> None:
    """Четыре шага пайплайна, как в experiment_lab.pipeline.run_pipeline."""

    @task
    def load_raw_task() -> dict[str, int]:
        """Генерация данных и загрузка в Raw (полная перезапись)."""
        return load_raw(load_config())

    @task
    def raw_checks_task() -> None:
        """Проверки исходных данных до трансформации."""
        ensure_passed(run_raw_checks(), "Raw")

    @task
    def staging_task() -> None:
        """Raw -> Staging по SQL-файлу пакета."""
        run_sql_file(STAGING_SQL)

    @task
    def mart_task() -> None:
        """Staging -> Mart по SQL-файлу пакета."""
        run_sql_file(MART_SQL)

    @task
    def mart_checks_task() -> None:
        """Проверки витрины после сборки Mart."""
        ensure_passed(run_mart_checks(), "Mart")

    @task
    def analysis_task() -> int:
        """Статистика и запись строки в experiment_results."""
        config = load_config()
        stats = calculate(config)
        return save_result(config, stats)

    (
        load_raw_task()
        >> raw_checks_task()
        >> staging_task()
        >> mart_task()
        >> mart_checks_task()
        >> analysis_task()
    )


experiment_lab_pipeline()
