import pytest

from stapled.analyze.atomic_observations import build_scu_observations
from stapled.infer.atomic_em import fit_categorical, publication_gate


def test_em_masks_unknown_and_withholds_without_heldout_gate():
    model = fit_categorical([("source-a", "support", True), ("source-a", "unknown", False)], anchors={0: True})
    assert model["observations"] == 1
    assert publication_gate(.02, [.0, .01], heldout_adjudicated=79) == "withheld"


def test_publication_requires_superiority_and_all_controls_noninferior():
    assert publication_gate(.02, [.0, .01], heldout_adjudicated=80) == "published"
    assert publication_gate(0, [.0, -.01], heldout_adjudicated=80) == "withheld"


def test_em_counts_every_state_that_the_observation_builder_emits():
    """2 supports, 1 contradiction, 1 omission, 1 masked: 4 votes, alpha=1 over 3 states."""
    rows = [
        {"group_id": "a", "coverage": "eligible", "support_ids": ["s1"]},
        {"group_id": "b", "coverage": "eligible", "support_ids": ["s2"]},
        {"group_id": "c", "coverage": "eligible", "conflict_ids": ["c1"]},
        {"group_id": "d", "coverage": "eligible"},
        {"group_id": "e", "coverage": "collector_unavailable", "conflict_ids": ["c2"]},
    ]
    states = [observation.state for observation in build_scu_observations(rows)]
    model = fit_categorical([("outlet", state, True) for state in states])
    assert model["observations"] == 4
    assert model["theta_source"]["outlet"] == pytest.approx(
        {"support": 3 / 7, "explicit_contradiction": 2 / 7, "eligible_omission": 2 / 7}
    )
