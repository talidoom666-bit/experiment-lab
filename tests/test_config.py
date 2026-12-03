"""Тесты чтения и валидации конфигурации эксперимента."""

import json
from pathlib import Path

import pytest

from experiment_lab.config import load_config

BASE_CONFIG = {
    "experiment_name": "test_experiment",
    "hypothesis": "проверка валидации",
    "number_of_users": 1000,
    "seed": 7,
    "group_b_assignment_probability": 0.5,
    "purchase_probability_a": 0.1,
    "purchase_probability_b": 0.12,
    "start_at": "2026-11-01T00:00:00Z",
    "end_at": "2026-11-15T00:00:00Z",
    "alpha": 0.05,
}


def write_config(tmp_path: Path, **overrides) -> Path:
    """Создаёт временный конфиг с подменёнными полями."""
    path = tmp_path / "experiment.json"
    path.write_text(json.dumps({**BASE_CONFIG, **overrides}, ensure_ascii=False), encoding="utf-8")
    return path


def test_loads_project_config():
    config = load_config()
    assert config.experiment_name == "checkout_button_test"
    assert config.number_of_users == 10000
    assert config.alpha == 0.05
    assert config.start_at.tzinfo is not None


def test_loads_custom_config(tmp_path):
    config = load_config(write_config(tmp_path))
    assert config.number_of_users == 1000
    assert config.purchase_probability_b == 0.12


def test_rejects_probability_out_of_range(tmp_path):
    with pytest.raises(ValueError, match="alpha"):
        load_config(write_config(tmp_path, alpha=1.5))


def test_rejects_missing_field(tmp_path):
    payload = {key: value for key, value in BASE_CONFIG.items() if key != "seed"}
    path = tmp_path / "broken.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="seed"):
        load_config(path)


def test_rejects_datetime_without_timezone(tmp_path):
    with pytest.raises(ValueError, match="часовой пояс"):
        load_config(write_config(tmp_path, start_at="2026-11-01T00:00:00"))


def test_rejects_inverted_period(tmp_path):
    with pytest.raises(ValueError, match="start_at"):
        load_config(write_config(tmp_path, start_at="2026-11-20T00:00:00Z"))


def test_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "no_such_config.json")
