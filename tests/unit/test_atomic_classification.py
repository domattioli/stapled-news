import pytest

from stapled.analyze.atomic_match import match_atoms
from stapled.analyze.atomic_summary import build_scus, classify_scu, summarize_support
from stapled.extract.atomic import Atom


def test_shared_core_requires_complete_panel_dependencies_and_two_strata():
    assert classify_scu(0.8, 0.9, {"left", "right"}, False, False) == "insufficient panel"
    assert classify_scu(0.8, 0.9, {"left"}, True, False) == "partial coverage"
    assert classify_scu(0.8, 0.9, {"left", "right"}, True, False) == "shared core"


def test_dispute_is_orthogonal_to_classification():
    result = classify_scu(0.8, 0.9, {"left", "right"}, True, True)
    assert result == "shared core"


def test_scu_grouping_uses_stable_id_and_retains_conflict_flag():
    atoms = [
        Atom("b", (0, 1), "Government", "approves", "plan", "affirmed", "asserted", None, None, None, None, None, event_id="e", aspect="decision"),
        Atom("a", (0, 1), "Government", "approves", "plan", "negated", "asserted", None, None, None, None, None, event_id="e", aspect="decision"),
    ]
    scus = build_scus(atoms)
    assert len(scus) == 1
    assert scus[0].occurrence_ids == ("a", "b")
    assert scus[0].has_dispute is True


def test_summary_reports_raw_and_balanced_without_reallocating_missing_panel():
    support = summarize_support({"left": (1, 2), "right": None}, {"left": .5, "right": .5}, raw_outlets=(2, 3))
    assert (support.raw_outlet, support.raw_group, support.balanced, support.bounds) == (2/3, .5, .5, (.25, .75))


def _atom(occurrence_id, **changes):
    fields = {"subject": "Justice Department", "polarity": "affirmed", "abstention_reason": None, **changes}
    return Atom(
        occurrence_id, (0, 1), fields["subject"], "files", "suit", fields["polarity"], "asserted",
        None, None, None, None, fields["abstention_reason"], event_id="e", aspect="legal_action",
    )


def test_scu_groups_every_pair_that_matching_calls_equivalent_or_contradictory():
    """Same subject in other letter case: one fact with a dispute, not two undisputed facts."""
    atoms = [_atom("a"), _atom("b", subject="Justice department"), _atom("c", subject="JUSTICE DEPARTMENT", polarity="negated")]
    assert {r.relation for r in match_atoms(atoms, "e", "legal_action")} == {"equivalence", "contradiction"}
    scus = build_scus(atoms)
    assert [(s.occurrence_ids, s.has_dispute) for s in scus] == [(("a", "b", "c"), True)]


def test_abstained_atoms_never_form_a_scu():
    assert build_scus([_atom("a", abstention_reason="coordination")]) == []


@pytest.mark.parametrize(
    ("balanced", "mass", "expected"),
    [
        (0.75, 0.75, "shared core"),
        (0.74, 0.75, "partial coverage"),
        (0.75, 0.74, "partial coverage"),
        (None, 1.0, "insufficient panel"),
    ],
)
def test_shared_core_thresholds_are_inclusive(balanced, mass, expected):
    assert classify_scu(balanced, mass, {"left", "right"}, True, False) == expected
