"""Профили пользователей: Mockaroo -> локальный CSV -> Faker.

Профили не содержат user_id и signup_at: они добавляются из seed,
поэтому результат не зависит от источника данных.
"""

from __future__ import annotations

import csv
import io
import os
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import requests

from experiment_lab.config import ExperimentConfig, load_config

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MOCKAROO_URL = "https://api.mockaroo.com/api/{schema}"
REQUIRED_COLUMNS = ("email", "first_name", "last_name", "country")
REQUEST_TIMEOUT_SECONDS = 20
SIGNUP_DAYS_BEFORE_START = 90


@dataclass(frozen=True)
class Profile:
    """Будущая строка raw_users до загрузки в базу."""

    user_id: int
    email: str
    first_name: str
    last_name: str
    country: str
    signup_at: datetime


def _parse_csv(text: str) -> list[dict[str, str]]:
    """Разбирает CSV с заголовком и проверяет обязательные колонки."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("данные пустые: нет строки заголовка")
    missing = [name for name in REQUIRED_COLUMNS if name not in reader.fieldnames]
    if missing:
        raise ValueError(f"в данных нет колонок: {', '.join(missing)}")
    return [{name: (row.get(name) or "").strip() for name in REQUIRED_COLUMNS} for row in reader]


def _rows_from_mockaroo(count: int) -> list[dict[str, str]]:
    """Скачивает CSV с Mockaroo. RuntimeError означает «источник недоступен»."""
    api_key = os.environ.get("MOCKAROO_API_KEY", "").strip()
    schema = os.environ.get("MOCKAROO_SCHEMA", "").strip()
    if not api_key or not schema:
        raise RuntimeError("не заданы MOCKAROO_API_KEY и MOCKAROO_SCHEMA")
    try:
        response = requests.get(
            MOCKAROO_URL.format(schema=schema),
            params={"count": count, "key": api_key},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.RequestException as error:
        raise RuntimeError(f"нет связи: {error}") from error
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}")
    return _parse_csv(response.text)


def _resolve_path(path_text: str) -> Path:
    """Относительный путь считается от корня проекта, абсолютный берётся как есть."""
    path = Path(path_text)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _rows_from_file(path_text: str) -> list[dict[str, str]]:
    """Читает локальный CSV. RuntimeError означает «файла нет»."""
    path = _resolve_path(path_text)
    if not path.is_file():
        raise RuntimeError(f"файл не найден: {path}")
    return _parse_csv(path.read_text(encoding="utf-8-sig"))


def _rows_from_faker(count: int, seed: int) -> list[dict[str, str]]:
    """Генерирует профили офлайн. seed_instance делает последовательность повторяемой.

    Импорт внутри функции: Faker установлен только в образе Airflow, а модуль
    импортируется и в образе приложения (там ему Faker не нужен).
    """
    from faker import Faker

    fake = Faker("en_US")
    fake.seed_instance(seed)
    return [
        {
            "email": fake.email(),
            "first_name": fake.first_name(),
            "last_name": fake.last_name(),
            "country": fake.country(),
        }
        for _ in range(count)
    ]


def _build_profiles(rows: list[dict[str, str]], config: ExperimentConfig) -> list[Profile]:
    """Добавляет user_id (порядковый номер) и signup_at (случайная дата из seed)."""
    generator = random.Random(config.seed)
    signup_from = config.start_at - timedelta(days=SIGNUP_DAYS_BEFORE_START)
    window_seconds = int((config.start_at - signup_from).total_seconds())
    seen: set[str] = set()
    profiles: list[Profile] = []
    for user_id, row in enumerate(rows, start=1):
        email = row["email"] or f"user{user_id}@example.com"
        if email in seen:
            email = f"user{user_id}@example.com"
        seen.add(email)
        profiles.append(
            Profile(
                user_id=user_id,
                email=email,
                first_name=row["first_name"],
                last_name=row["last_name"],
                country=row["country"],
                signup_at=signup_from + timedelta(seconds=generator.randint(0, window_seconds)),
            )
        )
    return profiles


def load_profiles(config: ExperimentConfig, count: int | None = None) -> tuple[str, list[Profile]]:
    """Возвращает (название источника, профили). Источник нужен для логов и отчёта."""
    needed = config.number_of_users if count is None else count
    rows: list[dict[str, str]] = []
    source = ""

    try:
        rows = _rows_from_mockaroo(needed)
        source = "mockaroo"
    except RuntimeError as error:
        print(f"Mockaroo недоступен: {error}")

    csv_path = os.environ.get("MOCKAROO_CSV_PATH", "").strip()
    if not rows and csv_path:
        try:
            rows = _rows_from_file(csv_path)
            source = "csv"
        except RuntimeError as error:
            print(f"CSV недоступен: {error}")

    if not rows:
        rows = _rows_from_faker(needed, config.seed)
        source = "faker"

    if len(rows) < needed:
        raise ValueError(f"источник {source} вернул {len(rows)} строк, нужно {needed}")

    return source, _build_profiles(rows[:needed], config)


def main() -> None:
    """Проверка вручную: python -m experiment_lab.mockaroo_client"""
    config = load_config()
    source, profiles = load_profiles(config)
    print(f"Источник: {source}")
    print(f"Профилей: {len(profiles)}, уникальных email: {len({p.email for p in profiles})}")
    first_signup = min(p.signup_at for p in profiles)
    last_signup = max(p.signup_at for p in profiles)
    print(f"Подписки: {first_signup:%Y-%m-%d} — {last_signup:%Y-%m-%d}")
    print("Первые три:")
    for profile in profiles[:3]:
        print(
            f"  {profile.user_id:>5} | {profile.email:<32} | "
            f"{profile.first_name} {profile.last_name} | {profile.country}"
        )


if __name__ == "__main__":
    main()
