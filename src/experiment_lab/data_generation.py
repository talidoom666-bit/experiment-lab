"""Генерация назначений групп A/B и событий воронки view -> add_to_cart -> purchase."""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from experiment_lab.config import ExperimentConfig, load_config
from experiment_lab.mockaroo_client import Profile, load_profiles

# Доли воронки. Покупка задаётся конфигом, просмотр и корзина — свойствами продукта,
# поэтому пока зашиты константами: в experiment.json их добавлять не стали.
VIEW_RATE = 0.80
CART_RATE_AFTER_VIEW = 0.35

# Сессия: просмотр в течение 15 минут после назначения,
# корзина и покупка — каждый шаг не дольше часа.
VIEW_DELAY = timedelta(minutes=15)
CART_DELAY = timedelta(minutes=60)
PURCHASE_DELAY = timedelta(minutes=60)
SESSION_TAIL = VIEW_DELAY + CART_DELAY + PURCHASE_DELAY
# Конец периода — исключающая граница: последний момент строго раньше end_at.
END_MARGIN = timedelta(seconds=1)

GROUP_A = "A"
GROUP_B = "B"
PURCHASE_EVENT = "purchase"


@dataclass(frozen=True)
class Assignment:
    """Будущая строка raw_assignments."""

    user_id: int
    group_name: str
    assigned_at: datetime


@dataclass(frozen=True)
class Event:
    """Будущая строка raw_events."""

    event_id: int
    user_id: int
    event_type: str
    occurred_at: datetime


def _moment(generator: random.Random, start: datetime, end: datetime) -> datetime:
    """Случайный момент между start и end; если окно пустое, возвращает начало."""
    if end <= start:
        return start
    return start + timedelta(seconds=generator.randint(0, int((end - start).total_seconds())))

def _delay(generator: random.Random, maximum: timedelta) -> timedelta:
    """Случайная задержка от 1 секунды до maximum включительно."""
    return timedelta(seconds=generator.randint(1, int(maximum.total_seconds())))

def generate_assignments(config: ExperimentConfig, profiles: list[Profile]) -> list[Assignment]:
    """Делит пользователей на A/B и раздаёт время назначения внутри периода эксперимента."""
    generator = random.Random(config.seed + 1)
    assignments: list[Assignment] = []
    for profile in profiles:
        group_name = GROUP_B if generator.random() < config.group_b_assignment_probability else GROUP_A
        assignments.append(
            Assignment(
                user_id=profile.user_id,
                group_name=group_name,
                assigned_at=_moment(generator, config.start_at, config.end_at - SESSION_TAIL),
            )
        )
    return assignments


def generate_events(config: ExperimentConfig, assignments: list[Assignment]) -> list[Event]:
    """Строит воронку. Покупка — вероятность группы, просмотр и корзина — доли продукта."""
    generator = random.Random(config.seed + 2)
    purchase_rates = {
        GROUP_A: config.purchase_probability_a,
        GROUP_B: config.purchase_probability_b,
    }
    events: list[Event] = []

    def add(user_id: int, event_type: str, occurred_at: datetime) -> None:
        events.append(
            Event(
                event_id=len(events) + 1,
                user_id=user_id,
                event_type=event_type,
                occurred_at=occurred_at,
            )
        )

    for assignment in assignments:
        purchased = generator.random() < purchase_rates[assignment.group_name]
        viewed = purchased or generator.random() < VIEW_RATE
        if not viewed:
            continue

        last_moment = config.end_at - END_MARGIN
        view_at = min(assignment.assigned_at + _delay(generator, VIEW_DELAY), last_moment)
        add(assignment.user_id, "view", view_at)

        in_cart = purchased or generator.random() < CART_RATE_AFTER_VIEW
        if not in_cart:
            continue

        cart_at = min(view_at + _delay(generator, CART_DELAY), last_moment)
        add(assignment.user_id, "add_to_cart", cart_at)

        if not purchased:
            continue

        add(assignment.user_id, "purchase", min(cart_at + _delay(generator, PURCHASE_DELAY), last_moment))


    return events


def main() -> None:
    """Проверка вручную: python -m experiment_lab.data_generation"""
    config = load_config()
    source, profiles = load_profiles(config)
    assignments = generate_assignments(config, profiles)
    events = generate_events(config, assignments)

    print(f"Источник профилей: {source}")
    print(f"Пользователей: {len(profiles)}, назначений: {len(assignments)}")

    group_by_user = {assignment.user_id: assignment.group_name for assignment in assignments}
    buyers = {GROUP_A: set(), GROUP_B: set()}
    for event in events:
        if event.event_type == PURCHASE_EVENT:
            buyers[group_by_user[event.user_id]].add(event.user_id)

    users = Counter(assignment.group_name for assignment in assignments)
    for group_name in (GROUP_A, GROUP_B):
        rate = len(buyers[group_name]) / users[group_name]
        print(
            f"  {group_name}: пользователей {users[group_name]}, "
            f"покупателей {len(buyers[group_name])}, CR {rate:.2%}"
        )

    print(f"События: {len(events)}")
    for event_type, count in Counter(event.event_type for event in events).most_common():
        print(f"  {event_type}: {count}")

    assigned_at = {assignment.user_id: assignment.assigned_at for assignment in assignments}
    early = sum(1 for event in events if event.occurred_at < assigned_at[event.user_id])
    print(f"Событий раньше назначения: {early}")
    late = sum(1 for event in events if event.occurred_at > config.end_at)
    print(f"Событий позже конца периода: {late}")

    first_event = min(event.occurred_at for event in events)
    last_event = max(event.occurred_at for event in events)
    print(f"Период событий: {first_event:%Y-%m-%d} — {last_event:%Y-%m-%d}")
    print(f"Доля группы B: {users[GROUP_B] / len(assignments):.4f}")


if __name__ == "__main__":
    main()
