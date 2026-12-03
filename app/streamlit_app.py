"""Streamlit-страница эксперимента: KPI-карточки, график конверсии, пересчёт статистики."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from experiment_lab.analysis import (
    GroupStats,
    calculate,
    compute_stats,
    load_daily_progress,
    minimum_detectable_effect,
    required_users_per_group,
    save_result,
)
from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.db import connect

st.set_page_config(page_title="Experiment Lab", page_icon="🧪", layout="wide")


@st.cache_data(ttl=30)
def load_latest_result() -> dict[str, object] | None:
    """Последняя строка журнала experiment_results."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT result_id, calculated_at, users_a, users_b, conversions_a, conversions_b, "
            "       cr_a, cr_b, absolute_diff, relative_uplift, p_value, ci_lower, ci_upper, "
            "       alpha, srm_p_value, srm_passed "
            "FROM experiment_results "
            "ORDER BY calculated_at DESC, result_id DESC "
            "LIMIT 1"
        )
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [description[0] for description in cursor.description]
    return dict(zip(columns, row))


@st.cache_data(ttl=30)
def load_mart() -> pd.DataFrame:
    """Накопительная конверсия по дням и группам для графика."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT experiment_day, group_name, users_total, users_converted, conversion_rate "
            "FROM mart_experiment_daily "
            "ORDER BY experiment_day, group_name"
        )
        rows = cursor.fetchall()
        columns = [description[0] for description in cursor.description]
    return pd.DataFrame(rows, columns=columns)


@st.cache_data(ttl=30)
def load_daily_p_values(alpha: float, expected_b_share: float) -> pd.DataFrame:
    """p-value на конец каждого дня: видно, на какой день тест «созрел»."""
    rows = []
    for item in load_daily_progress():
        stats = compute_stats(item.group_a, item.group_b, alpha, expected_b_share)
        rows.append({"day": pd.Timestamp(item.experiment_day), "p_value": stats.p_value})
    return pd.DataFrame(rows)


@st.cache_data(ttl=30)
def load_history(limit: int = 5) -> pd.DataFrame:
    """Последние расчёты из журнала experiment_results."""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT result_id, calculated_at, users_a, users_b, cr_a, cr_b, "
            "       absolute_diff, relative_uplift, p_value, ci_lower, ci_upper, srm_passed "
            "FROM experiment_results "
            "ORDER BY calculated_at DESC, result_id DESC "
            "LIMIT %s",
            (limit,),
        )
        rows = cursor.fetchall()
        columns = [description[0] for description in cursor.description]
    return pd.DataFrame(rows, columns=columns)


config: ExperimentConfig = load_config()

st.title("Experiment Lab")
st.caption(f"Эксперимент: {config.experiment_name} — {config.hypothesis}")

if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

result = load_latest_result()
mart = load_mart()

if result is None:
    st.warning("Расчётов ещё нет. Нажмите «Пересчитать статистику».")
else:
    counts = st.columns(2)
    counts[0].metric("Пользователей в A", f"{int(result['users_a']):,}".replace(",", " "))
    counts[1].metric("Пользователей в B", f"{int(result['users_b']):,}".replace(",", " "))

    cards = st.columns(2)
    cards[0].metric(
        "Конверсия A (контроль)",
        f"{float(result['cr_a']):.2%}",
        help=f"{result['conversions_a']} покупателей из {result['users_a']} пользователей",
    )
    cards[1].metric(
        "Конверсия B (новая кнопка)",
        f"{float(result['cr_b']):.2%}",
        delta=f"{float(result['absolute_diff']) * 100:+.2f} п.п.",
        help=f"{result['conversions_b']} покупателей из {result['users_b']} пользователей",
    )

    alpha = float(result["alpha"])
    p_value = float(result["p_value"])
    absolute_diff = float(result["absolute_diff"])
    uplift = None if result["relative_uplift"] is None else float(result["relative_uplift"])
    significant = p_value < alpha

    details = st.columns(4)
    details[0].metric("Абсолютная разница", f"{absolute_diff * 100:+.2f} п.п.")
    details[1].metric("Относительный uplift", "—" if uplift is None else f"{uplift:+.2%}")
    details[2].metric("p-value", f"{p_value:.6f}")
    details[3].metric("alpha", f"{alpha:g}")

    st.markdown(
        f"**Доверительный интервал** разницы (Newcombe, 95%): "
        f"[{float(result['ci_lower']) * 100:+.2f}; {float(result['ci_upper']) * 100:+.2f}] п.п.  \n"
        f"**SRM** (ожидалось 50/50): p-value = {float(result['srm_p_value']):.4f} — "
        f"{'проверка пройдена' if result['srm_passed'] else 'ПРОВЕРКА НЕ ПРОЙДЕНА'}  \n"
        f"**Последний расчёт**: {result['calculated_at']:%Y-%m-%d %H:%M}, result_id = {result['result_id']}"
    )

    if not result["srm_passed"]:
        st.error(
            "SRM не пройдена: распределение по группам отличается от ожидаемого. "
            "Такой результат интерпретировать нельзя — сначала нужно разобраться со сплитом."
        )

    if not result["srm_passed"]:
        interpretation = "Сначала устраните проблему со сплитом: сравнение групп сейчас некорректно."
    elif significant:
        interpretation = (
            f"Группа B конвертирует лучше на {absolute_diff * 100:+.2f} п.п. "
            f"({uplift:+.2%} относительно A). p-value = {p_value:.4f} < {alpha}: "
            "такую разницу трудно объяснить случайностью сплита. С вероятностью 95% истинный "
            f"эффект лежит в диапазоне от {float(result['ci_lower']) * 100:+.2f} "
            f"до {float(result['ci_upper']) * 100:+.2f} п.п."
        )
    else:
        interpretation = (
            f"Разница {absolute_diff * 100:+.2f} п.п. статистически не значима: "
            f"p-value = {p_value:.4f} ≥ {alpha}. Это не доказывает отсутствие эффекта — "
            "возможно, данных недостаточно. С вероятностью 95% истинный эффект лежит в диапазоне "
            f"от {float(result['ci_lower']) * 100:+.2f} до {float(result['ci_upper']) * 100:+.2f} п.п."
        )
    st.info(interpretation)

    group_a = GroupStats("A", int(result["users_a"]), int(result["conversions_a"]))
    group_b = GroupStats("B", int(result["users_b"]), int(result["conversions_b"]))
    mde = minimum_detectable_effect(group_a, group_b, alpha)
    capacity = (
        f"Чтобы уверенно поймать наблюдаемый эффект {absolute_diff * 100:+.2f} п.п., нужно около "
        f"{required_users_per_group(group_a.conversion_rate, absolute_diff, alpha):,} "
        "пользователей в каждой группе.".replace(",", " ")
        if absolute_diff > 0
        else "Наблюдаемый эффект неположительный, поэтому расчёт нужного объёма выборки не имеет смысла."
    )
    st.caption(
        f"Мощность теста: при {int(result['users_a']):,} и {int(result['users_b']):,} пользователях "
        f"тест надёжно замечает эффект от {mde * 100:.2f} п.п. (мощность 80%). {capacity}".replace(",", " ")
    )

if mart.empty:
    st.info("Витрина mart_experiment_daily пуста — сначала запустите пайплайн.")
else:
    chart_source = mart.assign(conversion_rate=mart["conversion_rate"].astype(float))
    chart = chart_source.pivot(index="experiment_day", columns="group_name", values="conversion_rate")
    chart.columns = [f"Группа {name}" for name in chart.columns]
    st.subheader("Накопительная конверсия по дням")
    st.line_chart(chart)

    daily = load_daily_p_values(config.alpha, config.group_b_assignment_probability)
    if not daily.empty:
        st.subheader("Динамика p-value по дням")
        line = (
            alt.Chart(daily)
            .mark_line(point=True)
            .encode(
                x=alt.X("day:T", title="День эксперимента"),
                y=alt.Y("p_value:Q", title="p-value", scale=alt.Scale(zero=False)),
                tooltip=[alt.Tooltip("day:T", title="День"), alt.Tooltip("p_value:Q", format=".6f")],
            )
        )
        threshold = (
            alt.Chart(pd.DataFrame({"alpha": [config.alpha]}))
            .mark_rule(strokeDash=[6, 4], color="#d62728")
            .encode(y="alpha:Q")
        )
        st.altair_chart(line + threshold)

        significant_days = daily.loc[daily["p_value"] < config.alpha, "day"]
        if significant_days.empty:
            st.caption(f"Порог alpha = {config.alpha} не достигнут ни в один день.")
        else:
            st.caption(
                f"Порог alpha = {config.alpha} впервые достигнут {significant_days.min():%d.%m.%Y}: "
                "до этого дня вывод о превосходстве B был бы преждевременным."
            )

history = load_history()
if not history.empty:
    st.subheader("История расчётов")
    st.dataframe(history, hide_index=True)
    st.download_button(
        "Скачать историю (CSV)",
        data=history.to_csv(index=False).encode("utf-8"),
        file_name="experiment_results.csv",
        mime="text/csv",
    )

if st.button("Пересчитать статистику", type="primary"):
    with st.spinner("Считаем по данным Staging..."):
        stats = calculate(config)
        result_id = save_result(config, stats)
    st.session_state["flash"] = f"Расчёт сохранён: result_id = {result_id}"
    st.cache_data.clear()
    st.rerun()
