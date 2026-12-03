"""Загрузка сгенерированных данных в слой Raw."""

from __future__ import annotations

from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.data_generation import generate_assignments, generate_events
from experiment_lab.db import connect
from experiment_lab.mockaroo_client import load_profiles

# Полная перезагрузка: старые строки удаляем, новые вставляем в одной транзакции.
TRUNCATE_SQL = "TRUNCATE TABLE raw_events, raw_assignments, raw_users"

INSERT_USERS_SQL = (
    "INSERT INTO raw_users (user_id, email, first_name, last_name, country, signup_at) "
    "VALUES (%s, %s, %s, %s, %s, %s)"
)
INSERT_ASSIGNMENTS_SQL = (
    "INSERT INTO raw_assignments (user_id, group_name, assigned_at) VALUES (%s, %s, %s)"
)
INSERT_EVENTS_SQL = (
    "INSERT INTO raw_events (event_id, user_id, event_type, occurred_at) VALUES (%s, %s, %s, %s)"
)


def load_raw(config: ExperimentConfig) -> dict[str, int]:
    """Пересобирает Raw целиком и возвращает количество вставленных строк."""
    source, profiles = load_profiles(config)
    assignments = generate_assignments(config, profiles)
    events = generate_events(config, assignments)

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(TRUNCATE_SQL)
        cursor.executemany(
            INSERT_USERS_SQL,
            [
                (item.user_id, item.email, item.first_name, item.last_name, item.country, item.signup_at)
                for item in profiles
            ],
        )
        cursor.executemany(
            INSERT_ASSIGNMENTS_SQL,
            [(item.user_id, item.group_name, item.assigned_at) for item in assignments],
        )
        cursor.executemany(
            INSERT_EVENTS_SQL,
            [(item.event_id, item.user_id, item.event_type, item.occurred_at) for item in events],
        )

    print(f"Источник профилей: {source}")
    return {"raw_users": len(profiles), "raw_assignments": len(assignments), "raw_events": len(events)}


def main() -> None:
    """Проверка вручную: python -m experiment_lab.load_raw"""
    config = load_config()
    counts = load_raw(config)
    for table_name, inserted in counts.items():
        print(f"  вставлено в {table_name}: {inserted}")

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM raw_users), "
            "(SELECT count(*) FROM raw_assignments), "
            "(SELECT count(*) FROM raw_events), "
            "(SELECT count(*) FROM raw_events WHERE event_type = 'purchase'), "
            "(SELECT max(occurred_at) FROM raw_events)"
        )
        users, assignments, events, purchases, last_event = cursor.fetchone()
        print(f"В базе: users={users}, assignments={assignments}, events={events}, purchases={purchases}")
        print(f"Последнее событие: {last_event:%Y-%m-%d %H:%M:%S %Z}")


if __name__ == "__main__":
    main()
