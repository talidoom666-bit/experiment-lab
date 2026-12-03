"""Чтение и проверка параметров эксперимента из config/experiment.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Путь по умолчанию: <корень проекта>/config/experiment.json
# __file__ — путь к этому файлу, parents[2] поднимается на два уровня вверх из src/experiment_lab/
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "experiment.json"

REQUIRED_FIELDS = (
    "experiment_name",
    "hypothesis",
    "number_of_users",
    "seed",
    "group_b_assignment_probability",
    "purchase_probability_a",
    "purchase_probability_b",
    "start_at",
    "end_at",
    "alpha",
)


@dataclass(frozen=True)
class ExperimentConfig:
    """Проверенные параметры. frozen=True запрещает менять поля после создания."""

    experiment_name: str
    hypothesis: str
    number_of_users: int
    seed: int
    group_b_assignment_probability: float
    purchase_probability_a: float
    purchase_probability_b: float
    start_at: datetime
    end_at: datetime
    alpha: float


def _require_text(raw: dict, key: str) -> str:
    """Возвращает непустую строку или падает с понятным сообщением."""
    value = raw[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key}: ожидалась непустая строка, получено {value!r}")
    return value.strip()


def _require_number(raw: dict, key: str, caster):
    """Приводит значение к числу int/float; при неудаче сообщает, какое поле виновато."""
    try:
        return caster(raw[key])
    except (TypeError, ValueError):
        raise ValueError(f"{key}: ожидалось число, получено {raw[key]!r}") from None


def _parse_datetime(raw: dict, key: str) -> datetime:
    """Превращает строку ISO 8601 с суффиксом Z в datetime с часовым поясом."""
    text = _require_text(raw, key).replace("Z", "+00:00")
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{key}: неверный формат даты, ожидался ISO 8601") from None
    if value.tzinfo is None:
        raise ValueError(f"{key}: нужен часовой пояс, например 2026-11-01T00:00:00Z")
    return value


def _require_probability(raw: dict, key: str) -> float:
    """Вероятность должна быть строго между 0 и 1."""
    value = _require_number(raw, key, float)
    if not 0 < value < 1:
        raise ValueError(f"{key}: вероятность должна быть строго между 0 и 1, получено {value}")
    return value


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> ExperimentConfig:
    """Читает JSON, проверяет значения и возвращает ExperimentConfig."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"не найден файл конфигурации: {config_path}")

    with config_path.open(encoding="utf-8") as file:
        raw = json.load(file)

    missing = [key for key in REQUIRED_FIELDS if key not in raw]
    if missing:
        raise ValueError(f"{config_path.name}: нет обязательных полей: {', '.join(missing)}")

    config = ExperimentConfig(
        experiment_name=_require_text(raw, "experiment_name"),
        hypothesis=_require_text(raw, "hypothesis"),
        number_of_users=_require_number(raw, "number_of_users", int),
        seed=_require_number(raw, "seed", int),
        group_b_assignment_probability=_require_probability(raw, "group_b_assignment_probability"),
        purchase_probability_a=_require_probability(raw, "purchase_probability_a"),
        purchase_probability_b=_require_probability(raw, "purchase_probability_b"),
        start_at=_parse_datetime(raw, "start_at"),
        end_at=_parse_datetime(raw, "end_at"),
        alpha=_require_probability(raw, "alpha"),
    )

    if config.number_of_users <= 0:
        raise ValueError(f"number_of_users: должно быть больше 0, получено {config.number_of_users}")
    if config.start_at >= config.end_at:
        raise ValueError("start_at должен быть раньше end_at")

    return config


def main() -> None:
    """Проверка вручную: python -m experiment_lab.config"""
    config = load_config()
    days = (config.end_at - config.start_at).days
    print(f"Эксперимент: {config.experiment_name}")
    print(f"Пользователей: {config.number_of_users}, seed={config.seed}")
    print(f"Вероятность попасть в B: {config.group_b_assignment_probability:.2f}")
    print(
        "Вероятность покупки: "
        f"A={config.purchase_probability_a:.2f}, B={config.purchase_probability_b:.2f}"
    )
    print(f"Период: {config.start_at.isoformat()} — {config.end_at.isoformat()} ({days} дней)")
    print(f"alpha={config.alpha}")


if __name__ == "__main__":
    main()
