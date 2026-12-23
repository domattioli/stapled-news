"""Verdict of a synthetic run against its planted truth."""

import pytest

from stapled.db import connect
from stapled.recover.score import score


def _scored_run(wrong_states, est_reliability):
    """
    One run over 20 events and 5 outlets with planted reliability 0.5 to 0.9.
    wrong_states: how many events get the wrong state. Returns (score result, stored row).
    """
    conn = connect(":memory:")
    corpus_id = conn.execute(
        "INSERT INTO corpus (seed, validation_status) VALUES (1, 'PASSED')"
    ).lastrowid
    run_id = conn.execute(
        "INSERT INTO inference_run (created_at, corpus_id, status) VALUES ('2026-01-01', ?, 'converged')",
        (corpus_id,),
    ).lastrowid
    for i in range(20):
        event_id = conn.execute(
            "INSERT INTO event (corpus_id, label, true_state) VALUES (?, 'e', ?)", (corpus_id, i % 2)
        ).lastrowid
        inferred = 1 - i % 2 if i < wrong_states else i % 2
        conn.execute(
            "INSERT INTO run_event_result (run_id, event_id, inferred_state, confidence) VALUES (?, ?, ?, 0.9)",
            (run_id, event_id, inferred),
        )
    for i, est in enumerate(est_reliability):
        outlet_id = conn.execute("INSERT INTO outlet (name) VALUES (?)", (f"o{i}",)).lastrowid
        conn.execute(
            "INSERT INTO outlet_truth (corpus_id, outlet_id, reliability, bias) VALUES (?, ?, ?, 0)",
            (corpus_id, outlet_id, 0.5 + 0.1 * i),
        )
        conn.execute(
            "INSERT INTO run_outlet_result (run_id, outlet_id, est_reliability) VALUES (?, ?, ?)",
            (run_id, outlet_id, est),
        )
    result = score(conn, run_id)
    stored = conn.execute(
        "SELECT state_accuracy, reliability_rank_corr, verdict FROM recovery_report WHERE run_id = ?", (run_id,)
    ).fetchone()
    return result, tuple(stored)


RIGHT_ORDER = [0.4, 0.6, 0.7, 0.8, 0.9]
WRONG_ORDER = RIGHT_ORDER[::-1]


@pytest.mark.parametrize(
    ("wrong_states", "est_reliability", "accuracy", "rank_corr", "verdict"),
    [
        (0, RIGHT_ORDER, 1.0, 1.0, "PASS"),
        (3, RIGHT_ORDER, 0.85, 1.0, "PASS"),
        (4, RIGHT_ORDER, 0.8, 1.0, "FAIL"),
        (0, WRONG_ORDER, 1.0, -1.0, "FAIL"),
        (20, WRONG_ORDER, 0.0, -1.0, "FAIL"),
    ],
)
def test_pass_needs_both_the_states_and_the_ranking(
    wrong_states, est_reliability, accuracy, rank_corr, verdict
):
    result, stored = _scored_run(wrong_states, est_reliability)
    assert result["state_accuracy"] == pytest.approx(accuracy)
    assert result["reliability_rank_corr"] == pytest.approx(rank_corr)
    assert result["verdict"] == verdict
    assert stored == pytest.approx((accuracy, rank_corr, verdict))
