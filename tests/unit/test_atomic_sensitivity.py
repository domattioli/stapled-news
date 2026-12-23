import pytest

from stapled.analyze.atomic_sensitivity import (
    effective_n,
    leave_one_out_ranges,
    owner_sensitivity,
    sensitivity_ranges,
)


def test_group_and_stratum_leave_out_ranges_are_deterministic():
    values = {"g2": (0.6, "right"), "g1": (0.8, "left")}
    assert leave_one_out_ranges(values) == (0.6, 0.8)


def test_owner_sensitivity_exposes_alternate_home_allocations():
    assert owner_sensitivity({"family": ["left", "right"]})["family"] == ("left", "right")


def test_effective_n_duplicate_and_all_leave_dimensions_are_explicit():
    assert effective_n([.5, .5]) == 2.0
    ranges = sensitivity_ranges({"g1": (.5, "left", "owner-a"), "g2": (.8, "right", "owner-b")})
    assert set(ranges) == {"leave_group", "leave_stratum", "owner"}


def test_leave_out_ranges_drop_one_unit_at_a_time_and_average_the_rest():
    values = {
        "g1": (1.0, "left", "a"),
        "g2": (1.0, "left", "b"),
        "g3": (0.0, "right", "b"),
        "g4": (1.0, "center", "c"),
    }
    ranges = sensitivity_ranges(values)
    assert ranges["leave_group"] == pytest.approx((2 / 3, 1.0))
    assert ranges["leave_stratum"] == pytest.approx((0.5, 1.0))
    assert ranges["owner"] == pytest.approx((2 / 3, 1.0))
    assert leave_one_out_ranges({name: value[:2] for name, value in values.items()}) == ranges["leave_group"]


def test_leaving_out_the_only_stratum_is_undefined_not_stable():
    ranges = sensitivity_ranges({"g1": (1.0, "left", "a"), "g2": (0.0, "left", "b")})
    assert ranges == {"leave_group": (0.0, 1.0), "leave_stratum": (None, None), "owner": (0.0, 1.0)}
    assert sensitivity_ranges({}) == dict.fromkeys(ranges, (None, None))


def test_effective_n_is_kish_and_zero_without_weight():
    assert effective_n([3.0, 1.0]) == pytest.approx(1.6)
    assert effective_n([]) == 0.0
    assert effective_n([0.0, 0.0]) == 0.0
