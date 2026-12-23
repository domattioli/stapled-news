"""Known-answer tests for the contested-subgroup bootstrap."""

import hashlib
import importlib.util
import json
import pathlib
import sys

import numpy as np
import pytest

SCRIPT = pathlib.Path(__file__).parents[2] / "scripts" / "bootstrap_contested_mae.py"


def _load():
    spec = importlib.util.spec_from_file_location("bootstrap_contested_mae", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


boot = _load()


def _row(naive, reliability, label):
    return {"naive_score": naive, "reliability_score": reliability, "anchor_label": label}


def test_improvement_is_positive_when_reliability_is_closer_for_either_label():
    d = boot.improvements([_row(0.5, 0.75, 1), _row(0.5, 0.75, 0), _row(0.5, 0.5, 1)])
    assert d.tolist() == [0.25, -0.25, 0.0]


def test_constant_gap_gives_zero_width_interval():
    result = boot.analyze_contested([_row(0.5, 0.75, 1)] * 12)
    assert result["mean_improvement"] == 0.25
    assert result["percentile_interval"] == [0.25, 0.25]
    assert result["bca_interval"] is None  # undefined without spread
    assert (result["n_improved"], result["n_worsened"], result["n_tied"]) == (12, 0, 0)


def test_symmetric_noise_straddles_zero():
    half = np.random.default_rng(0).normal(0, 0.1, 40)
    d = np.concatenate([half, -half])
    low, high = boot.percentile_interval(d)
    assert low < 0 < high
    bca_low, bca_high = boot.bca_interval(d)
    assert bca_low < 0 < bca_high
    assert boot.sign_flip_p_value(d) > 0.9


def test_clear_shift_is_detected_by_all_three_methods():
    d = np.random.default_rng(1).normal(0.1, 0.05, 40)
    assert boot.percentile_interval(d)[0] > 0
    assert boot.bca_interval(d)[0] > 0
    assert boot.sign_flip_p_value(d) < 0.001


def test_interval_coverage_is_near_nominal():
    rng = np.random.default_rng(7)
    true_mean, n_sims = 0.02, 600
    hits = 0
    for i in range(n_sims):
        low, high = boot.percentile_interval(rng.normal(true_mean, 0.1, 50), 1000, seed=i)
        hits += low <= true_mean <= high
    # Monte Carlo standard error is 0.009; the percentile method undercovers slightly at n=50.
    assert 0.91 <= hits / n_sims <= 0.98


def test_unanimous_events_are_excluded_from_the_subgroup_only():
    rows = [_row(0.5, 0.75, 1), _row(0.5, 0.75, 1), _row(1.0, 1.0, 1), _row(0.0, 0.0, 1)]
    assert boot.analyze_contested(rows)["n"] == 2
    everything = boot.analyze(rows)
    assert (everything["n"], everything["n_tied"]) == (4, 2)
    assert everything["mean_improvement"] == 0.125


def test_empty_subgroup_raises_clear_error():
    with pytest.raises(ValueError, match="no contested events: none of the 2 rows"):
        boot.analyze_contested([_row(1.0, 1.0, 1), _row(0.0, 0.0, 0)])
    with pytest.raises(ValueError, match="empty"):
        boot.percentile_interval(np.array([]))


def test_leave_one_out_range_shows_a_single_dominant_event():
    rows = [_row(0.5, 0.5, 1)] * 9 + [_row(0.5, 1.0, 1)]
    result = boot.analyze_contested(rows)
    assert result["mean_improvement"] == pytest.approx(0.05)
    assert result["leave_one_out_mean_range"] == pytest.approx([0.0, 0.5 / 9])


def test_same_seed_gives_the_same_interval():
    d = np.random.default_rng(3).exponential(0.1, 30)
    assert boot.percentile_interval(d) == boot.percentile_interval(d)
    assert boot.percentile_interval(d) != boot.percentile_interval(d, seed=1)


def test_main_writes_both_versions_without_touching_the_input(tmp_path, monkeypatch, capsys):
    rows = [_row(0.5, 0.75, 1), _row(0.5, 0.625, 0), _row(1.0, 1.0, 1)]
    source, out = tmp_path / "rows.json", tmp_path / "out.json"
    source.write_text(json.dumps({"per_event": rows}))
    before = source.read_bytes()
    monkeypatch.setattr(sys, "argv", ["x", "--rows", str(source), "--out", str(out)])
    boot.main()
    result = json.loads(out.read_text())
    assert (result["contested"]["n"], result["all_events"]["n"]) == (2, 3)
    assert result["contested_mean_by_label"]["0"] == {"n": 1, "mean_improvement": -0.125}
    assert source.read_bytes() == before


def test_committed_result_follows_from_the_committed_rows():
    results = SCRIPT.parents[1] / "results_us"
    committed = json.loads((results / "bootstrap_contested_mae.json").read_text())
    raw = (results / "ab_test_reliability_pyramid.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == committed["input_sha256"]
    fresh = boot.analyze_contested(json.loads(raw)["per_event"], seed=1)
    for key in ("n", "n_improved", "n_worsened", "n_tied"):
        assert fresh[key] == committed["contested"][key]
    assert fresh["mean_improvement"] == pytest.approx(committed["contested"]["mean_improvement"])
    # Another seed moves the interval ends by Monte Carlo error only.
    assert fresh["percentile_interval"] == pytest.approx(
        committed["contested"]["percentile_interval"], abs=0.002
    )
