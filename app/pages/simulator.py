"""Симулятор A/B-теста: параметры моделируются в памяти, без записи в PostgreSQL."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime

import streamlit as st

from experiment_lab.analysis import (
    ExperimentStats,
    GroupStats,
    compute_stats,
    minimum_detectable_effect,
    required_users_per_group,
)
from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.data_generation import Assignment, Event, generate_assignments, generate_events
from experiment_lab.mockaroo_client import Profile

st.set_page_config(page_title="Симулятор A/B-теста", page_icon="🎲", layout="wide")

GROUP_A = "A"
GROUP_B = "B"
PURCHASE_EVENT = "purchase"
USER_OPTIONS = [100, 500, 1000, 2000, 5000, 10000]


def summarize(assignments: list[Assignment], events: list[Event]) -> dict[str, GroupStats]:
    """Сводит сгенерированные объекты в те же GroupStats, что читаются из Staging."""
    group_by_user = {assignment.user_id: assignment.group_name for assignment in assignments}
    buyers: dict[str, set[int]] = {GROUP_A: set(), GROUP_B: set()}
    for event in events:
        if event.event_type == PURCHASE_EVENT:
            buyers[group_by_user[event.user_id]].add(event.user_id)
    users = Counter(assignment.group_name for assignment in assignments)
    return {
        name: GroupStats(name, users[name], len(buyers[name]))
        for name in (GROUP_A, GROUP_B)
    }


def synthetic_profiles(count: int, start_at: datetime) -> list[Profile]:
    """Профили-заглушки: симулятору нужны только идентификаторы пользователей.

    Имена, email и страна в статистике не участвуют, поэтому Faker здесь не нужен,
    а в образе приложения его и нет.
    """
    return [
        Profile(
            user_id=user_id,
            email=f"user{user_id}@example.com",
            first_name="",
            last_name="",
            country="",
            signup_at=start_at,
        )
        for user_id in range(1, count + 1)
    ]


def simulate(
    base_config: ExperimentConfig,
    users: int,
    rate_a: float,
    rate_b: float,
    seed: int,
) -> ExperimentStats:
    """Считает эксперимент «как если бы»: генерация и статистика в памяти, без БД."""
    simulated = replace(
        base_config,
        number_of_users=users,
        seed=seed,
        purchase_probability_a=rate_a,
        purchase_probability_b=rate_b,
    )
    assignments = generate_assignments(simulated, synthetic_profiles(users, simulated.start_at))
    events = generate_events(simulated, assignments)
    groups = summarize(assignments, events)
    return compute_stats(
        groups[GROUP_A],
        groups[GROUP_B],
        simulated.alpha,
        simulated.group_b_assignment_probability,
    )


config: ExperimentConfig = load_config()

st.title("Симулятор A/B-теста")
st.caption(
    "Эксперимент моделируется в памяти по тем же правилам, что и настоящий пайплайн: "
    "назначения A/B, воронка событий, z-тест и интервал Ньюкомба. "
    "В PostgreSQL ничего не записывается, журнал расчётов не пополняется."
)

with st.form("simulation_form"):
    users = st.select_slider(
        "Пользователей в эксперименте",
        options=USER_OPTIONS,
        value=1000,
        help="Поровну между A и B, как в настоящем эксперименте",
    )
    rate_columns = st.columns(2)
    rate_a = rate_columns[0].slider("Вероятность покупки в A", 0.02, 0.30, 0.10, 0.01)
    rate_b = rate_columns[1].slider("Вероятность покупки в B", 0.02, 0.30, 0.12, 0.01)
    seed = st.number_input("seed (для воспроизводимости)", min_value=0, max_value=10_000, value=42, step=1)
    submitted = st.form_submit_button("Запустить симуляцию", type="primary")

if submitted:
    with st.spinner("Генерируем пользователей, события и считаем статистику..."):
        stats = simulate(config, int(users), float(rate_a), float(rate_b), int(seed))
    st.session_state["simulation_result"] = {
        "stats": stats,
        "users": int(users),
        "rate_a": float(rate_a),
        "rate_b": float(rate_b),
        "seed": int(seed),
    }

simulation = st.session_state.get("simulation_result")
if simulation is None:
    st.info("Задайте параметры и нажмите «Запустить симуляцию».")
else:
    stats = simulation["stats"]
    true_effect = (simulation["rate_b"] - simulation["rate_a"]) * 100

    cards = st.columns(2)
    cards[0].metric(
        "Конверсия A",
        f"{stats.group_a.conversion_rate:.2%}",
        help=f"{stats.group_a.conversions} из {stats.group_a.users}",
    )
    cards[1].metric(
        "Конверсия B",
        f"{stats.group_b.conversion_rate:.2%}",
        delta=f"{stats.absolute_diff * 100:+.2f} п.п.",
        help=f"{stats.group_b.conversions} из {stats.group_b.users}",
    )

    details = st.columns(4)
    details[0].metric("p-value", f"{stats.p_value:.6f}")
    details[1].metric(
        "Доверительный интервал, п.п.",
        f"{stats.ci_lower * 100:+.2f} … {stats.ci_upper * 100:+.2f}",
    )
    details[2].metric("SRM p-value", f"{stats.srm_p_value:.4f}")
    details[3].metric("Результат", "значимо" if stats.p_value < stats.alpha else "не значимо")

    group_a = stats.group_a
    group_b = stats.group_b
    mde = minimum_detectable_effect(group_a, group_b, stats.alpha)
    needed = required_users_per_group(
        group_a.conversion_rate,
        max(abs(true_effect) / 100, 0.001),
        stats.alpha,
    )
    st.caption(
        f"В модели заложен истинный эффект {true_effect:+.2f} п.п.; тест с {simulation['users']} "
        f"пользователями надёжно замечает эффект от {mde * 100:.2f} п.п. "
        f"Для гарантированного обнаружения эффекта {true_effect:+.2f} п.п. нужно около "
        f"{needed:,} пользователей в каждой группе.".replace(",", " ")
    )

    if simulation["rate_a"] == simulation["rate_b"]:
        st.warning(
            "Вероятности покупки в группах одинаковы, то есть истинного эффекта нет. "
            f"Любая значимость здесь — ложноположительный результат; при alpha = {stats.alpha} "
            "он случается примерно в 5% запусков. Поменяйте seed и запустите снова."
        )
    elif stats.p_value < stats.alpha:
        st.success(
            "Тест увидел эффект. Обратите внимание: значимость ещё не означает, что оценка точна — "
            "смотрите на ширину доверительного интервала."
        )
    else:
        st.warning(
            "Эффект есть в модели, но тест его не увидел: данных мало. "
            "Это и есть мощность теста — способность заметить реальный эффект."
        )
