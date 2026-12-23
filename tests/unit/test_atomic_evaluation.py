import pytest

from stapled.analyze.atomic_evaluation import evaluate_annotations, validate_split


def test_annotation_split_is_disjoint_and_insufficient_counts_are_inconclusive():
    validate_split(set(range(20)), set(range(20, 100)))
    report = evaluate_annotations(20, 79, 79, {"atom_precision": .99})
    assert report.status == "inconclusive"
    with pytest.raises(ValueError, match="overlap"):
        validate_split({1}, {1})


def test_heldout_metrics_are_reported_only_when_input_exists():
    report = evaluate_annotations(20, 80, 80, {"atom_precision": .91, "match_precision": .96, "conflict_precision": .96})
    assert report.status == "pass"


@pytest.mark.parametrize("counts", [(19, 80, 80), (20, 79, 80), (20, 80, 79)])
def test_each_annotation_count_gate_is_enforced(counts):
    metrics = {"atom_precision": 1.0, "match_precision": 1.0, "conflict_precision": 1.0}
    assert evaluate_annotations(20, 80, 80, metrics).status == "pass"
    assert evaluate_annotations(*counts, metrics).status == "inconclusive"


@pytest.mark.parametrize("name, below", [("atom_precision", 0.89), ("match_precision", 0.94), ("conflict_precision", 0.94)])
def test_each_precision_gate_is_enforced(name, below):
    metrics = {"atom_precision": 0.90, "match_precision": 0.95, "conflict_precision": 0.95}
    assert evaluate_annotations(20, 80, 80, metrics).status == "pass"
    assert evaluate_annotations(20, 80, 80, {**metrics, name: below}).status == "fail"
    del metrics[name]
    assert evaluate_annotations(20, 80, 80, metrics).status == "fail"
