"""Подключение к PostgreSQL из Python по параметрам окружения контейнера."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import Connection

# Те же имена, что в docker-compose.yml: внутри контейнера это host=postgres, port=5432.
REQUIRED_ENV = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")


def connection_params() -> dict[str, object]:
    """Собирает параметры подключения. Пароль не попадает в строку, поэтому спецсимволы не ломают подключение."""
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        raise RuntimeError("не заданы переменные окружения: " + ", ".join(missing))
    return {
        "host": os.environ["POSTGRES_HOST"],
        "port": int(os.environ["POSTGRES_PORT"]),
        "dbname": os.environ["POSTGRES_DB"],
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "connect_timeout": 10,
    }


@contextmanager
def connect() -> Iterator[Connection]:
    """Открывает соединение и гарантированно закрывает его в конце блока with."""
    with psycopg.connect(**connection_params()) as connection:
        yield connection


def main() -> None:
    """Проверка вручную: python -m experiment_lab.db"""
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, version()")
        database, role, version = cursor.fetchone()
        print(f"База: {database}, роль: {role}")
        print(f"Сервер: {version.split(',')[0]}")

        cursor.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        print(f"Таблиц в public: {len(tables)}")
        for name in tables:
            print(f"  {name}")


if __name__ == "__main__":
    main()
