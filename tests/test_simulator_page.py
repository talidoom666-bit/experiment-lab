"""Регрессионный тест страницы-симулятора: кнопка не должна падать.

Проверяет в том числе конфликт ключей session_state и виджетов
(`st.form("simulation")` и `st.session_state["simulation"]`).
"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / "app" / "pages" / "simulator.py"


def test_simulator_page_runs_without_errors():
    page = AppTest.from_file(str(PAGE), default_timeout=120)
    page.run()
    assert not page.exception

    page.select_slider[0].set_value(200)
    page.slider[0].set_value(0.10)
    page.slider[1].set_value(0.12)
    page.button[0].click()
    page.run()

    assert not page.exception
    labels = [metric.label for metric in page.metric]
    assert "Конверсия A" in labels
    assert "p-value" in labels
