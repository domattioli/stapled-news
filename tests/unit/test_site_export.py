"""Tests for the static run report (export_run)."""

import json

import pytest

from stapled.db import connect, insert_and_get_id
from stapled.export.site import export_run
from stapled.gates import GateError


def _run_db(tmp_path, outlets, event_label="Senate passes bill", corpus_id=None, confidence=0.9):
    """A converged run over the given outlets with one event."""
    conn = connect(str(tmp_path / "run.db"))
    if corpus_id is not None:
        conn.execute("INSERT INTO corpus (id, seed) VALUES (?, 1)", (corpus_id,))
    run_id = insert_and_get_id(
        conn,
        "INSERT INTO inference_run (created_at, corpus_id, claim_set_hash, status, iterations, "
        "log_likelihood, config_json) VALUES ('2024-01-01', ?, 'h', 'converged', 3, -1.0, '{}')",
        (corpus_id,),
    )
    event_id = insert_and_get_id(conn, "INSERT INTO event (label) VALUES (?)", (event_label,))
    weights = []
    for name in outlets:
        oid = insert_and_get_id(conn, "INSERT INTO outlet (name) VALUES (?)", (name,))
        conn.execute(
            "INSERT INTO run_outlet_result (run_id, outlet_id, est_reliability, est_bias, est_calibration) "
            "VALUES (?, ?, 0.8, 0.1, 1.0)",
            (run_id, oid),
        )
        weights.append({"outlet_id": oid, "weight": 0.5, "reason": "covered"})
    conn.execute(
        "INSERT INTO run_event_result (run_id, event_id, inferred_state, confidence, corroboration, "
        "weighting_json) VALUES (?, ?, 1, ?, 'triangulated', ?)",
        (run_id, event_id, confidence, json.dumps(weights)),
    )
    conn.commit()
    return conn, run_id


def _export(tmp_path, conn, run_id):
    out = tmp_path / "site"
    export_run(conn, run_id, str(out))
    return (out / f"run_{run_id}.html").read_text(), json.loads((out / f"run_{run_id}.json").read_text())


def test_isot_run_report_explains_its_pseudo_outlets(tmp_path):
    conn, run_id = _run_db(tmp_path, ["reuters", "fake:politics"])
    page, data = _export(tmp_path, conn, run_id)
    assert "ISOT dataset labels (reuters + fake:&lt;channel&gt; pseudo-outlets)" in page
    assert data["footer_note"].startswith("Outlets derived from ISOT")


def test_other_real_runs_are_not_described_as_isot(tmp_path):
    conn, run_id = _run_db(tmp_path, ["nytimes.com", "foxnews.com"])
    page, data = _export(tmp_path, conn, run_id)
    assert "ISOT" not in page
    assert "footer_note" not in data


def test_report_escapes_headline_markup(tmp_path):
    """Event labels come from third-party headlines."""
    conn, run_id = _run_db(tmp_path, ["a.example", "b.example"], event_label="<img src=x onerror=alert(1)>")
    page, _ = _export(tmp_path, conn, run_id)
    assert "<img src=x" not in page
    assert "&lt;img src=x onerror=alert(1)&gt;" in page


def test_unscored_synthetic_run_is_refused_with_a_usable_command(tmp_path):
    conn, run_id = _run_db(tmp_path, ["a.example"], corpus_id=1)
    with pytest.raises(GateError, match=f"stapled score --run {run_id}'"):
        export_run(conn, run_id, str(tmp_path / "site"))
    assert not list((tmp_path / "site").glob("*.html"))


def test_report_lists_the_most_reliable_outlet_first(tmp_path):
    conn, run_id = _run_db(tmp_path, ["middle.com", "best.com", "worst.com"])
    for name, reliability in (("middle.com", 0.6), ("best.com", 0.9), ("worst.com", 0.2)):
        conn.execute(
            "UPDATE run_outlet_result SET est_reliability = ? "
            "WHERE outlet_id = (SELECT id FROM outlet WHERE name = ?)", (reliability, name),
        )
    page, data = _export(tmp_path, conn, run_id)
    assert [o["name"] for o in data["outlets"]] == ["best.com", "middle.com", "worst.com"]
    table = page[page.index("Outlet"):]
    positions = [table.rindex(name) for name in ("best.com", "middle.com", "worst.com")]
    assert positions == sorted(positions)


def test_report_rounds_confidence_to_the_nearest_percent(tmp_path):
    """0.57 * 100 is 56.99999999999999 in floating point."""
    page, data = _export(tmp_path, *_run_db(tmp_path, ["a.com"], confidence=0.57))
    assert data["events"][0]["confidence_pct"] == 57
    assert "57%" in page
