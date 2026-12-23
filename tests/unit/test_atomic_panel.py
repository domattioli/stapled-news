import pytest

from stapled.analyze.panel import FrozenPanel, balanced_support


def test_balanced_support_retains_missing_mass_and_excludes_unrated():
    result = balanced_support(
        {"left": (2, 4), "center": (1, 2), "right": None, "unrated": (9, 9)},
        {"left": 1 / 3, "center": 1 / 3, "right": 1 / 3},
    )
    assert result.balanced == 0.5
    assert result.represented_mass == 2 / 3
    assert result.bounds == (1 / 3, 2 / 3)
    assert result.effective_n == 16 / 3


def test_balanced_support_zero_data_is_explicitly_undefined():
    result = balanced_support({"left": None}, {"left": 1.0})
    assert (result.balanced, result.bounds, result.effective_n) == (None, (0.0, 1.0), 0.0)


def test_frozen_panel_requires_primary_weights_and_excludes_unrated():
    panel = FrozenPanel.create(["a"], {"left": 1/3, "center": 1/3, "right": 1/3}, provenance={"roster_sha": "a" * 64})
    assert panel.unrated_policy == "descriptive-excluded-primary"
    assert panel.provenance["roster_sha"] == "a" * 64


def test_stratum_without_eligible_groups_is_missing_mass():
    weights = {"left": 1 / 3, "center": 1 / 3, "right": 1 / 3}
    empty = balanced_support({"left": (2, 4), "center": (1, 2), "right": (0, 0)}, weights)
    assert empty == balanced_support({"left": (2, 4), "center": (1, 2), "right": None}, weights)
    assert balanced_support({"left": (0, 0)}, weights).balanced is None


def test_balanced_support_with_unequal_weights_is_the_weighted_mean():
    """0.5 * 1 + 0.25 * 0 over represented mass 0.75."""
    result = balanced_support({"left": (1, 1), "center": (0, 2), "right": None}, {"left": 0.5, "center": 0.25, "right": 0.25})
    assert result.balanced == pytest.approx(2 / 3)
    assert result.represented_mass == pytest.approx(0.75)
    assert result.bounds == pytest.approx((0.5, 0.75))


@pytest.mark.parametrize(
    "weights",
    [
        {"left": 0.5, "center": 0.5, "right": 0.5},
        {"left": 0.2, "center": 0.2, "right": 0.2},
        {"left": 0.5, "right": 0.5},
    ],
)
def test_frozen_panel_rejects_unnormalised_or_incomplete_weights(weights):
    with pytest.raises(ValueError, match="normalized"):
        FrozenPanel.create(["a"], weights)
