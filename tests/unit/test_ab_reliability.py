"""Tests for the reliability-weighted pyramid A/B script and its committed result."""

import importlib.util
import json
import pathlib
import sys

import numpy as np
import pytest

from stapled.db import connect

ROOT = pathlib.Path(__file__).parents[2]


def _load():
    sys.path.insert(0, str(ROOT / "scripts"))  # the script imports its sibling, as when run
    try:
        spec = importlib.util.spec_from_file_location(
            "ab_test_reliability_pyramid", ROOT / "scripts" / "ab_test_reliability_pyramid.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


ab = _load()

PANEL = {1, 2, 3}
GOOD = set(range(10, 16))
NOISY = set(range(20, 32))


def _claims(*pairs):
    return [{"outlet_id": o, "observation": obs, "certainty": 0.7} for o, obs in pairs]


def _simulated_events(n_events=200, seed=0):
    """Panel outlets are always right, GOOD outlets 95% and NOISY outlets 60% of the time."""
    rng = np.random.default_rng(seed)
    accuracy = dict.fromkeys(PANEL, 1.0) | dict.fromkeys(GOOD, 0.95) | dict.fromkeys(NOISY, 0.6)
    events = {}
    for eid in range(1, n_events + 1):
        state = int(rng.random() < 0.6)
        events[eid] = _claims(
            *(
                (int(o), state if rng.random() < accuracy[o] else 1 - state)
                for o in [
                    *rng.choice(sorted(PANEL), 1),
                    *rng.choice(sorted(GOOD), 3, replace=False),
                    *rng.choice(sorted(NOISY), 5, replace=False),
                ]
            )
        )
    return events


def test_corroboration_counts_outlets_not_articles():
    two_articles_one_outlet = _claims((1, 1), (2, 1), (10, 1), (10, 0))
    two_outlets = _claims((1, 1), (10, 1), (11, 0))
    no_panel = _claims((10, 1), (11, 1), (12, 1))
    events = {1: two_articles_one_outlet, 2: two_outlets, 3: no_panel}
    assert set(ab.eligible_events(events, PANEL)) == {2}


def test_split_is_disjoint_complete_and_seeded():
    train, test = ab.split_events(range(100), seed=42)
    assert not train & test
    assert train | test == set(range(100))
    assert (len(train), len(test)) == (70, 30)
    assert ab.split_events(range(100), 42) == (train, test)
    assert ab.split_events(range(100), 43) != (train, test)


def test_weights_ignore_test_events_and_the_panel(monkeypatch):
    events = _simulated_events(60)
    _, test_ids = ab.split_events(ab.eligible_events(events, PANEL), 42)
    tampered = {
        eid: [
            {**c, "observation": 1 - c["observation"]}
            if eid in test_ids or c["outlet_id"] in PANEL
            else c
            for c in claims
        ]
        for eid, claims in events.items()
    }
    fitted = []
    original = ab.fit_reliability

    def spy(train_claims, restarts):
        weights, diagnostics = original(train_claims, restarts)
        fitted.append(weights)
        return weights, diagnostics

    monkeypatch.setattr(ab, "fit_reliability", spy)
    ab.run_split(events, PANEL, restarts=1)
    ab.run_split(tampered, PANEL, restarts=1)
    assert fitted[0] == fitted[1]
    assert not fitted[0].keys() & PANEL


def test_score_event_known_answer_with_unseen_outlet():
    row = ab.score_event(_claims((1, 1), (10, 1), (10, 1), (99, 0)), PANEL, {10: 0.75})
    assert row["naive_score"] == pytest.approx(2 / 3)
    assert row["reliability_score"] == pytest.approx(1.5 / 2.0)  # the unseen outlet weighs 0.5
    assert (row["n_non_anchor"], row["n_non_anchor_outlets"], row["n_unseen_outlets"]) == (3, 2, 1)
    assert row["anchor_label"] == 1


def test_tied_panel_gives_no_label():
    assert ab.score_event(_claims((1, 1), (2, 0), (10, 1), (11, 1)), PANEL, {}) is None


def test_score_of_one_half_earns_half_credit():
    rows = [{"s": 0.5, "anchor_label": 1}, {"s": 0.9, "anchor_label": 1}]
    assert ab.accuracy(rows, "s") == 0.75
    assert ab.accuracy([{"s": 0.5, "anchor_label": 0}, {"s": 0.9, "anchor_label": 0}], "s") == 0.25


def test_planted_reliability_difference_is_detected():
    """Positive control: when outlets really differ, the test must show a benefit."""
    result = ab.run_split(_simulated_events(), PANEL, restarts=1)
    summary = result["summary"]
    assert summary["train_state_majority_agreement"] > 0.8  # classes are not switched
    assert summary["reliability_mae_vs_anchor"] < summary["naive_mae_vs_anchor"]
    interval = ab.analyze_contested(result["per_event"])["percentile_interval"]
    assert interval[0] > 0


def test_split_seed_shares_add_up():
    result = ab.run_split_seeds(_simulated_events(80), PANEL, [1, 2, 3], restarts=1)
    aggregate = result["aggregate"]
    assert [s["split_seed"] for s in result["splits"]] == [1, 2, 3]
    assert (
        aggregate["n_interval_above_zero"]
        + aggregate["n_interval_below_zero"]
        + aggregate["n_interval_straddling_zero"]
        == 3
    )
    assert aggregate["mean_seeds_per_contested_event"] >= 1


def _database(path, events):
    conn = connect(str(path))
    outlets = {c["outlet_id"] for claims in events.values() for c in claims}
    conn.executemany("INSERT INTO outlet (id, name) VALUES (?, ?)", [(o, f"o{o}.com") for o in outlets])
    article_id = 0
    for eid, claims in events.items():
        conn.execute("INSERT INTO event (id, label) VALUES (?, 'e')", (eid,))
        for c in claims:
            article_id += 1
            conn.execute(
                "INSERT INTO article (id, outlet_id, url) VALUES (?, ?, ?)",
                (article_id, c["outlet_id"], f"u{article_id}"),
            )
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, 0.7)",
                (article_id, eid, "occurred" if c["observation"] else "not-occurred"),
            )
    conn.commit()
    return conn


def test_main_runs_on_a_database_and_never_overwrites(tmp_path, monkeypatch, capsys):
    events = _simulated_events(60)
    conn = _database(tmp_path / "t.db", events)
    assert ab.load_real_claims(conn) == events
    conn.executemany(
        "INSERT INTO outlet_external_label (domain, fact, bias, source) VALUES (?, ?, 'center', 't')",
        [(f"o{o}.com", "high") for o in PANEL] + [("o10.com", "mixed"), ("absent.com", "high")],
    )
    conn.commit()
    ratings = tmp_path / "ratings.csv"
    ratings.write_text("outlet,fact\n" + "".join(f"o{o}.com,high\n" for o in PANEL) + "o10.com,low\n")
    assert ab.get_panel_outlets(conn) == ab.get_panel_outlets(conn, [str(ratings)]) == PANEL
    conn.close()

    out = tmp_path / "result.json"
    monkeypatch.setattr(sys, "argv", ["x", "--db", str(tmp_path / "t.db"), "--out", str(out)])
    ab.main()
    result = json.loads(out.read_text())
    assert result["summary"]["n_eligible_events"] == 60
    assert result["panel_outlets"] == ["o1.com", "o2.com", "o3.com"]
    before = out.read_bytes()
    with pytest.raises(SystemExit):
        ab.main()
    assert out.read_bytes() == before


def test_committed_pr40_summary_follows_from_its_rows():
    data = json.loads((ROOT / "results_us" / "ab_test_reliability_pyramid.json").read_text())
    rows, summary = data["per_event"], data["summary"]
    assert len(rows) == len({r["event_id"] for r in rows}) == summary["n_test_events"] == 116
    for scheme in ("naive", "reliability"):
        error = [abs(r[f"{scheme}_score"] - r["anchor_label"]) for r in rows]
        correct = [(r[f"{scheme}_score"] >= 0.5) == bool(r["anchor_label"]) for r in rows]
        assert np.mean(error) == pytest.approx(summary[f"{scheme}_mae_vs_anchor"])
        assert np.mean(correct) == pytest.approx(summary[f"{scheme}_accuracy_vs_anchor"])
