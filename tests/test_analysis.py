"""Тесты статистических расчётов на заранее известных числах."""

import pytest

from experiment_lab.analysis import (
    GroupStats,
    compute_stats,
    minimum_detectable_effect,
    newcombe_interval,
    required_users_per_group,
    srm_test,
    wilson_interval,
    z_test,
)


def test_wilson_interval_contains_proportion():
    lower, upper = wilson_interval(10, 100, 0.05)
    assert lower < 0.1 < upper
    assert 0 <= lower <= upper <= 1


def test_newcombe_matches_statsmodels():
    """Эталон: statsmodels.stats.proportion.confint_proportions_2indep(method="newcomb")."""
    group_a = GroupStats("A", 100, 10)
    group_b = GroupStats("B", 100, 15)
    lower, upper = newcombe_interval(group_a, group_b, 0.05)
    assert lower == pytest.approx(-0.043661, abs=1e-6)
    assert upper == pytest.approx(0.14416, abs=1e-6)


def test_z_test_matches_statsmodels():
    """Эталон: statsmodels.stats.proportion.proportions_ztest."""
    group_a = GroupStats("A", 5056, 505)
    group_b = GroupStats("B", 4944, 581)
    z, p_value = z_test(group_a, group_b)
    assert z == pytest.approx(2.833761908771382, abs=1e-9)
    assert p_value == pytest.approx(0.004600359297520118, abs=1e-9)


def test_z_test_small_difference_is_not_significant():
    _, p_value = z_test(GroupStats("A", 1000, 100), GroupStats("B", 1000, 101))
    assert p_value > 0.05


def test_srm_passes_balanced_split():
    p_value, passed = srm_test(GroupStats("A", 5056, 505), GroupStats("B", 4944, 581), 0.5)
    assert passed
    assert p_value == pytest.approx(0.2627137620854616, abs=1e-9)


def test_srm_detects_broken_split():
    p_value, passed = srm_test(GroupStats("A", 9000, 900), GroupStats("B", 1000, 120), 0.5)
    assert not passed
    assert p_value < 0.001


def test_compute_stats_is_consistent():
    stats = compute_stats(GroupStats("A", 5056, 505), GroupStats("B", 4944, 581), 0.05, 0.5)
    assert stats.absolute_diff == pytest.approx(
        stats.group_b.conversion_rate - stats.group_a.conversion_rate
    )
    assert stats.relative_uplift == pytest.approx(stats.absolute_diff / stats.group_a.conversion_rate)
    assert stats.ci_lower <= stats.absolute_diff <= stats.ci_upper
    assert stats.p_value < stats.alpha
    assert stats.srm_passed


def test_compute_stats_returns_none_uplift_for_zero_baseline():
    stats = compute_stats(GroupStats("A", 100, 0), GroupStats("B", 100, 5), 0.05, 0.5)
    assert stats.relative_uplift is None


def test_minimum_detectable_effect_and_sample_size():
    group_a = GroupStats("A", 5056, 505)
    group_b = GroupStats("B", 4944, 581)
    assert minimum_detectable_effect(group_a, group_b, 0.05) == pytest.approx(0.016802, abs=1e-6)
    assert required_users_per_group(group_a.conversion_rate, 0.0176, 0.05) == 4557


def test_required_users_rejects_zero_effect():
    with pytest.raises(ValueError):
        required_users_per_group(0.1, 0.0, 0.05)
