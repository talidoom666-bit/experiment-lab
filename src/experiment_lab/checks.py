"""Проверки качества данных: Raw перед трансформацией и Mart после сборки.

Каждая проверка возвращает результат, а не просто фильтрует строки:
задача в Airflow должна падать с понятным сообщением, если данные испорчены.
"""

from __future__ import annotations

from dataclasses import dataclass

from experiment_lab.db import connect


@dataclass(frozen=True)
class CheckResult:
    """Итог одной проверки."""

    name: str
    problems: int
    details: str

    @property
    def passed(self) -> bool:
        return self.problems == 0


def _count(sql: str) -> int:
    """Выполняет запрос, который возвращает одно число."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(sql)
        return int(cursor.fetchone()[0])


def run_raw_checks() -> list[CheckResult]:
    """Проверки исходных данных до преобразования в Staging."""
    return [
        CheckResult(
            "дубликаты пользователей",
            _count("SELECT count(*) - count(DISTINCT user_id) FROM raw_users"),
            "user_id должен быть уникальным",
        ),
        CheckResult(
            "дубликаты назначений",
            _count("SELECT count(*) - count(DISTINCT user_id) FROM raw_assignments"),
            "один пользователь — одно назначение",
        ),
        CheckResult(
            "пользователи без email или даты регистрации",
            _count(
                "SELECT count(*) FROM raw_users "
                "WHERE email IS NULL OR trim(email) = '' OR signup_at IS NULL"
            ),
            "email и signup_at обязательны",
        ),
        CheckResult(
            "недопустимые группы",
            _count("SELECT count(*) FROM raw_assignments WHERE group_name NOT IN ('A', 'B')"),
            "группа обязана быть A или B",
        ),
        CheckResult(
            "события без назначения",
            _count(
                "SELECT count(*) FROM raw_events e "
                "LEFT JOIN raw_assignments a ON a.user_id = e.user_id "
                "WHERE a.user_id IS NULL"
            ),
            "каждое событие принадлежит назначенному пользователю",
        ),
        CheckResult(
            "события раньше назначения",
            _count(
                "SELECT count(*) FROM raw_events e "
                "JOIN raw_assignments a ON a.user_id = e.user_id "
                "WHERE e.occurred_at < a.assigned_at"
            ),
            "пользователь не может взаимодействовать до попадания в эксперимент",
        ),
        CheckResult(
            "недопустимые типы событий",
            _count(
                "SELECT count(*) FROM raw_events "
                "WHERE event_type NOT IN ('view', 'add_to_cart', 'purchase')"
            ),
            "разрешены view, add_to_cart, purchase",
        ),
    ]


def run_mart_checks() -> list[CheckResult]:
    """Проверки витрины после сборки Mart."""
    return [
        CheckResult(
            "дубликаты строк витрины",
            _count(
                "SELECT count(*) - count(DISTINCT (experiment_day, group_name)) "
                "FROM mart_experiment_daily"
            ),
            "ключ (experiment_day, group_name) должен быть уникальным",
        ),
        CheckResult(
            "покупателей больше, чем пользователей",
            _count(
                "SELECT count(*) FROM mart_experiment_daily WHERE users_converted > users_total"
            ),
            "числитель не может превышать знаменатель",
        ),
        CheckResult(
            "накопленная конверсия уменьшается",
            _count(
                "WITH ordered AS ("
                "  SELECT users_converted, "
                "         lag(users_converted) OVER ("
                "             PARTITION BY group_name ORDER BY experiment_day) AS previous "
                "  FROM mart_experiment_daily) "
                "SELECT count(*) FROM ordered "
                "WHERE previous IS NOT NULL AND users_converted < previous"
            ),
            "накопленная метрика не может уменьшаться",
        ),
        CheckResult(
            "разное число дней в группах",
            _count(
                "SELECT max(days) - min(days) FROM ("
                "  SELECT group_name, count(DISTINCT experiment_day) AS days "
                "  FROM mart_experiment_daily GROUP BY group_name) per_group"
            ),
            "у обеих групп должен быть одинаковый набор дат",
        ),
    ]


def ensure_passed(results: list[CheckResult], scope: str) -> None:
    """Печатает результаты и падает, если хотя бы одна проверка не прошла."""
    for result in results:
        status = "OK" if result.passed else "ОШИБКА"
        print(f"[{scope}] {status}: {result.name} (проблем: {result.problems}) — {result.details}")
    failed = [result for result in results if not result.passed]
    if failed:
        names = ", ".join(result.name for result in failed)
        raise RuntimeError(f"проверки качества {scope} не пройдены: {names}")


def main() -> None:
    """Проверка вручную: python -m experiment_lab.checks"""
    ensure_passed(run_raw_checks(), "Raw")
    ensure_passed(run_mart_checks(), "Mart")
    print("Все проверки пройдены")


if __name__ == "__main__":
    main()
