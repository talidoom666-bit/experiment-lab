"""Статистика A/B-теста: z-тест, интервал Ньюкомба, проверка SRM.

Считаем на стандартной библиотеке, чтобы модуль работал и в образе Airflow
(там нет statsmodels). Корректность формулы сверяем со statsmodels отдельно.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from statistics import NormalDist

from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.db import connect

GROUP_A = "A"
GROUP_B = "B"
# Порог для SRM строже обычного alpha: проверка идёт на каждом запуске,
# и ложная тревога обходится дороже, чем пропущенный сдвиг в 5%.
SRM_ALPHA = 0.001


@dataclass(frozen=True)
class GroupStats:
    group_name: str
    users: int
    conversions: int

    @property
    def conversion_rate(self) -> float:
        return self.conversions / self.users


@dataclass(frozen=True)
class ExperimentStats:
    group_a: GroupStats
    group_b: GroupStats
    absolute_diff: float
    relative_uplift: float | None
    z_statistic: float
    p_value: float
    ci_lower: float
    ci_upper: float
    alpha: float
    srm_p_value: float
    srm_passed: bool


@dataclass(frozen=True)
class DayProgress:
    """Состояние эксперимента на конец дня: данные обоих групп из Mart."""

    experiment_day: date
    group_a: GroupStats
    group_b: GroupStats


def wilson_interval(successes: int, total: int, alpha: float) -> tuple[float, float]:
    """Интервал Уилсона для одной доли — строительный блок метода Ньюкомба."""
    z = NormalDist().inv_cdf(1 - alpha / 2)
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    half = z * math.sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total))
    return center - half / denominator, center + half / denominator


def newcombe_interval(group_a: GroupStats, group_b: GroupStats, alpha: float) -> tuple[float, float]:
    """Доверительный интервал для разницы p_b - p_a по методу Ньюкомба (hybrid score)."""
    p_a, p_b = group_a.conversion_rate, group_b.conversion_rate
    lower_a, upper_a = wilson_interval(group_a.conversions, group_a.users, alpha)
    lower_b, upper_b = wilson_interval(group_b.conversions, group_b.users, alpha)
    diff = p_b - p_a
    lower = diff - math.sqrt((p_b - lower_b) ** 2 + (upper_a - p_a) ** 2)
    upper = diff + math.sqrt((upper_b - p_b) ** 2 + (p_a - lower_a) ** 2)
    return lower, upper


def z_test(group_a: GroupStats, group_b: GroupStats) -> tuple[float, float]:
    """Двусторонний z-тест для двух долей с объединённой (pooled) оценкой дисперсии."""
    total = group_a.users + group_b.users
    pooled = (group_a.conversions + group_b.conversions) / total
    standard_error = math.sqrt(pooled * (1 - pooled) * (1 / group_a.users + 1 / group_b.users))
    if standard_error == 0:
        return 0.0, 1.0
    z = (group_b.conversion_rate - group_a.conversion_rate) / standard_error
    p_value = 2 * (1 - NormalDist().cdf(abs(z)))
    return z, min(1.0, max(0.0, p_value))


def srm_test(group_a: GroupStats, group_b: GroupStats, expected_b_share: float) -> tuple[float, bool]:
    """Проверка SRM: фактическая доля B соответствует заложенной вероятности?"""
    total = group_a.users + group_b.users
    expected = total * expected_b_share
    standard_error = math.sqrt(total * expected_b_share * (1 - expected_b_share))
    if standard_error == 0:
        return 1.0, True
    z = (group_b.users - expected) / standard_error
    p_value = 2 * (1 - NormalDist().cdf(abs(z)))
    return p_value, p_value >= SRM_ALPHA


def load_group_stats() -> dict[str, GroupStats]:
    """Читает размеры групп и число покупателей из Staging."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT a.group_name, "
            "       count(*)::integer AS users, "
            "       count(e.user_id)::integer AS buyers "
            "FROM stg_assignments a "
            "LEFT JOIN (SELECT DISTINCT user_id FROM stg_events WHERE event_type = 'purchase') e "
            "       ON e.user_id = a.user_id "
            "GROUP BY a.group_name"
        )
        rows = cursor.fetchall()
    return {name: GroupStats(name, users, buyers) for name, users, buyers in rows}


def compute_stats(
    group_a: GroupStats,
    group_b: GroupStats,
    alpha: float,
    expected_b_share: float,
) -> ExperimentStats:
    """Считает метрики по готовым сводкам групп (не обращается к базе)."""
    diff = group_b.conversion_rate - group_a.conversion_rate
    uplift = diff / group_a.conversion_rate if group_a.conversion_rate else None
    z, p_value = z_test(group_a, group_b)
    ci_lower, ci_upper = newcombe_interval(group_a, group_b, alpha)
    srm_p_value, srm_passed = srm_test(group_a, group_b, expected_b_share)

    return ExperimentStats(
        group_a=group_a,
        group_b=group_b,
        absolute_diff=diff,
        relative_uplift=uplift,
        z_statistic=z,
        p_value=p_value,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        alpha=alpha,
        srm_p_value=srm_p_value,
        srm_passed=srm_passed,
    )


def calculate(config: ExperimentConfig) -> ExperimentStats:
    """Считает все метрики эксперимента по данным Staging."""
    groups = load_group_stats()
    return compute_stats(
        groups[GROUP_A],
        groups[GROUP_B],
        config.alpha,
        config.group_b_assignment_probability,
    )


def load_daily_progress() -> list[DayProgress]:
    """Накопительные данные Mart по дням, готовые к расчёту p-value за каждый день."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT experiment_day, group_name, users_total, users_converted "
            "FROM mart_experiment_daily "
            "ORDER BY experiment_day"
        )
        rows = cursor.fetchall()

    by_day: dict[date, dict[str, GroupStats]] = {}
    for experiment_day, group_name, users, converted in rows:
        by_day.setdefault(experiment_day, {})[group_name] = GroupStats(group_name, users, converted)

    return [
        DayProgress(experiment_day, groups[GROUP_A], groups[GROUP_B])
        for experiment_day, groups in sorted(by_day.items())
        if GROUP_A in groups and GROUP_B in groups
    ]


def minimum_detectable_effect(group_a: GroupStats, group_b: GroupStats, alpha: float, power: float = 0.8) -> float:
    """Минимальный абсолютный эффект, который тест с такими группами заметит с заданной мощностью.

    Приближение по нормальному распределению: для планирования его достаточно,
    для точных расчётов на малых долях используют итеративные методы.
    """
    baseline = group_a.conversion_rate
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_beta = NormalDist().inv_cdf(power)
    standard_error = math.sqrt(baseline * (1 - baseline) * (1 / group_a.users + 1 / group_b.users))
    return (z_alpha + z_beta) * standard_error


def required_users_per_group(
    baseline_rate: float,
    absolute_effect: float,
    alpha: float,
    power: float = 0.8,
) -> int:
    """Сколько пользователей нужно в каждой группе, чтобы заметить заданный абсолютный эффект."""
    if absolute_effect <= 0:
        raise ValueError("absolute_effect должен быть больше 0")
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_beta = NormalDist().inv_cdf(power)
    numerator = 2 * (z_alpha + z_beta) ** 2 * baseline_rate * (1 - baseline_rate)
    return math.ceil(numerator / absolute_effect**2)

INSERT_RESULT_SQL = """
INSERT INTO experiment_results (
    experiment_name, users_a, users_b, conversions_a, conversions_b,
    cr_a, cr_b, absolute_diff, relative_uplift, z_statistic, p_value,
    ci_lower, ci_upper, alpha, srm_p_value, srm_passed
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
RETURNING result_id
"""


def save_result(config: ExperimentConfig, stats: ExperimentStats) -> int:
    """Добавляет строку в журнал расчётов и возвращает её result_id."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            INSERT_RESULT_SQL,
            (
                config.experiment_name,
                stats.group_a.users,
                stats.group_b.users,
                stats.group_a.conversions,
                stats.group_b.conversions,
                round(stats.group_a.conversion_rate, 6),
                round(stats.group_b.conversion_rate, 6),
                round(stats.absolute_diff, 6),
                None if stats.relative_uplift is None else round(stats.relative_uplift, 6),
                stats.z_statistic,
                stats.p_value,
                round(stats.ci_lower, 6),
                round(stats.ci_upper, 6),
                stats.alpha,
                stats.srm_p_value,
                stats.srm_passed,
            ),
        )
        return cursor.fetchone()[0]

def main() -> None:
    """Проверка вручную: python -m experiment_lab.analysis"""
    config = load_config()
    stats = calculate(config)

    print(f"Эксперимент: {config.experiment_name}")
    print(
        f"  A: пользователей {stats.group_a.users}, покупателей {stats.group_a.conversions}, "
        f"CR {stats.group_a.conversion_rate:.4%}"
    )
    print(
        f"  B: пользователей {stats.group_b.users}, покупателей {stats.group_b.conversions}, "
        f"CR {stats.group_b.conversion_rate:.4%}"
    )
    print(f"Разница: {stats.absolute_diff:+.4%}, uplift {stats.relative_uplift:+.2%}")
    print(f"z = {stats.z_statistic:.4f}, p-value = {stats.p_value:.6f}, alpha = {stats.alpha}")
    print(f"CI (Newcombe, {1 - stats.alpha:.0%}): [{stats.ci_lower:+.4f}; {stats.ci_upper:+.4f}]")
    verdict = "значимо" if stats.p_value < stats.alpha else "не значимо"
    print(f"Результат: {verdict}")
    print(f"SRM: p-value = {stats.srm_p_value:.4f}, пройдена: {stats.srm_passed}")
    result_id = save_result(config, stats)
    print(f"Сохранено в experiment_results: result_id = {result_id}")

if __name__ == "__main__":
    main()
