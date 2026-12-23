"""Deterministic descriptive sensitivity ranges."""

from collections import defaultdict


def _leave_out_range(units: dict[str, list[float]]) -> tuple[float | None, float | None]:
    """Range of the mean score over the remaining groups when each unit is left out in turn."""
    means = []
    for left_out in units:
        rest = [score for name, scores in sorted(units.items()) if name != left_out for score in scores]
        if rest:
            means.append(sum(rest) / len(rest))
    return (min(means), max(means)) if means else (None, None)


def leave_one_out_ranges(values: dict[str, tuple[float, str]]) -> tuple[float | None, float | None]:
    """Leave-one-group-out range of the mean; a single group gives its own score twice."""
    if len(values) == 1:
        score = next(iter(values.values()))[0]
        return (score, score)
    return _leave_out_range({name: [value[0]] for name, value in values.items()})


def owner_sensitivity(families: dict[str, list[str]]) -> dict[str, tuple[str, ...]]:
    """Return all declared home-stratum alternatives; no ownership collapse is implied."""
    return {family: tuple(sorted(set(stratum_list))) for family, stratum_list in sorted(families.items())}


def effective_n(weights: list[float]) -> float:
    squares = sum(weight * weight for weight in weights)
    return sum(weights) ** 2 / squares if squares else 0.0


def sensitivity_ranges(values: dict[str, tuple[float, str, str]]) -> dict[str, tuple[float | None, float | None]]:
    """Range of the mean score when one group, one stratum or one owner is left out.

    values maps a group to (score, stratum, owner). A dimension with one unit has
    nothing left to average, so its range is (None, None), not a stable point.
    """
    ranges = {}
    for dimension, unit_of in (
        ("leave_group", lambda name, value: name),
        ("leave_stratum", lambda name, value: value[1]),
        ("owner", lambda name, value: value[2]),
    ):
        units = defaultdict(list)
        for name, value in sorted(values.items()):
            units[unit_of(name, value)].append(value[0])
        ranges[dimension] = _leave_out_range(units)
    return ranges
