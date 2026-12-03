"""Тесты объекта результата проверок качества (без обращения к базе)."""

from experiment_lab.checks import CheckResult


def test_check_passed_when_no_problems():
    assert CheckResult("дубликаты", 0, "нет проблем").passed is True


def test_check_failed_when_problems_found():
    assert CheckResult("дубликаты", 3, "найдены дубликаты").passed is False
