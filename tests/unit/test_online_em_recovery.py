"""OnlineEM on planted Dawid-Skene streams: does it learn, stay stable and resume?"""

import json
import sqlite3

import numpy as np
import pytest

from stapled.db import connect
from stapled.infer.online_em import OnlineEM


def _add_event(conn, outlet_ids, observations, certainty=1.0):
    """Insert one event; observations holds 0, 1 or None (outlet silent) per outlet."""
    event_id = conn.execute("INSERT INTO event (label) VALUES ('e')").lastrowid
    for outlet_id, obs in zip(outlet_ids, observations):
        if obs is None:
            continue
        article_id = conn.execute(
            "INSERT INTO article (outlet_id, url) VALUES (?, ?)",
            (outlet_id, f"http://ex.com/{event_id}/{outlet_id}"),
        ).lastrowid
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
            (article_id, event_id, "occurred" if obs else "did-not-occur", certainty),
        )
    return event_id


def _add_outlets(conn, n):
    return [
        conn.execute("INSERT INTO outlet (name) VALUES (?)", (f"o{i}",)).lastrowid
        for i in range(n)
    ]


def _planted_stream(seed, sens, spec, n_events=400, pi=0.6, coverage=0.5):
    """Returns (conn, outlet_ids, event_ids, true_states) for known sens/spec."""
    rng = np.random.default_rng(seed)
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, len(sens))
    event_ids, states = [], []
    while len(event_ids) < n_events:
        state = int(rng.random() < pi)
        p_report_1 = sens if state else 1 - spec
        reported = (rng.random(len(sens)) < p_report_1).astype(int)
        covered = rng.random(len(sens)) < coverage
        if not covered.any():
            continue
        obs = [int(o) if c else None for o, c in zip(reported, covered)]
        event_ids.append(_add_event(conn, outlet_ids, obs))
        states.append(state)
    conn.commit()
    return conn, outlet_ids, event_ids, np.array(states)


def _train(em, event_ids, batch_size):
    """Stream the events once; returns P(state=1) per event at the time it was seen."""
    p1 = []
    for start in range(0, len(event_ids), batch_size):
        batch = event_ids[start : start + batch_size]
        result = em.e_step_batch(batch)
        em.accumulate(result["batch_stats"], start // batch_size)
        p1 += [result["posteriors"][e][1] for e in batch]
    return np.array(p1)


def test_m_step_changes_the_parameters_the_e_step_uses():
    """Two unreliable outlets must stop counting as much as eight reliable ones."""
    sens = np.array([0.9] * 8 + [0.55] * 2)
    gaps = []
    for seed in range(10):
        conn, outlet_ids, event_ids, _ = _planted_stream(seed, sens, sens)
        em = OnlineEM(outlet_ids, conn=conn)
        _train(em, event_ids, batch_size=8)
        accuracy = np.array([(em.sens[o] + em.spec[o]) / 2 for o in outlet_ids])
        gaps.append(accuracy[:8].mean() - accuracy[8:].mean())
        conn.close()
    # Planted gap 0.35. Without an M-step every outlet keeps 0.7 and the gap is 0.
    assert min(gaps) > 0.15, gaps
    assert 0.25 < np.mean(gaps) < 0.45, gaps


def test_m_step_never_reaches_zero_or_one():
    """An outlet that always reports 1 must not make an event impossible."""
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, 3)
    events = [_add_event(conn, outlet_ids, [1, 1, 1]) for _ in range(40)]
    conn.commit()
    em = OnlineEM(outlet_ids, conn=conn)
    _train(em, events, batch_size=4)
    for value in [*em.sens.values(), *em.spec.values()]:
        assert 0.01 <= value <= 0.99


def test_class_prior_follows_the_stream():
    """85% of the planted events are in state 1; pi started at 0.5 and stayed there."""
    accuracy_param = np.full(10, 0.8)
    estimates = []
    for seed in range(10):
        conn, outlet_ids, event_ids, _ = _planted_stream(
            seed, accuracy_param, accuracy_param, pi=0.85
        )
        em = OnlineEM(outlet_ids, conn=conn)
        _train(em, event_ids, batch_size=8)
        estimates.append(em.pi)
        stored = conn.execute("SELECT prior_pi FROM em_state WHERE id = 1").fetchone()[0]
        assert stored == em.pi
        conn.close()
    assert abs(np.mean(estimates) - 0.85) < 0.06, estimates


def test_class_prior_uses_the_posteriors_argument_if_given():
    """Without it, pi moves towards the posteriors that e_step_batch put in batch_stats."""
    conn, outlet_ids, event_ids, _ = _planted_stream(3, np.full(5, 0.8), np.full(5, 0.8), n_events=20)
    gamma = 2**-0.6  # step size of batch 0
    given = {event_id: np.array([0.9, 0.1]) for event_id in event_ids}
    for posteriors in (None, given):
        for table in ("em_suffstats", "em_state", "reliability_snapshot"):
            conn.execute(f"DELETE FROM {table}")
        em = OnlineEM(outlet_ids, conn=conn)
        result = em.e_step_batch(event_ids)
        share = np.mean([p[1] for p in (posteriors or result["posteriors"]).values()])
        em.accumulate(result["batch_stats"], 0, posteriors=posteriors)
        assert em.pi == pytest.approx((1 - gamma) * 0.5 + gamma * share)
        # The two sources must differ, or ignoring the argument would go unnoticed
        assert (share < 0.2) == (posteriors is given)


def test_tiny_batches_do_not_swap_the_two_states():
    """One event per batch: the first updates of pi and sens/spec see a single event."""
    accuracies = []
    for seed in range(12):
        rng = np.random.default_rng(1000 + seed)
        sens, spec = rng.uniform(0.55, 0.95, 10), rng.uniform(0.55, 0.95, 10)
        conn, outlet_ids, event_ids, states = _planted_stream(seed, sens, spec)
        em = OnlineEM(outlet_ids, conn=conn)
        p1 = _train(em, event_ids, batch_size=1)
        accuracies.append(np.mean((p1[200:] > 0.5) == states[200:]))
        conn.close()
    # Without smoothing in the M-step the worst stream labels 33% of events correctly.
    assert min(accuracies) > 0.7, accuracies


def test_batch_may_hold_more_events_than_sqlite_allows_variables():
    conn, outlet_ids, event_ids, _ = _planted_stream(0, np.full(3, 0.8), np.full(3, 0.8), n_events=60)
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 50)
    em = OnlineEM(outlet_ids, conn=conn)
    assert set(em.e_step_batch(event_ids)["posteriors"]) == set(event_ids)


def test_event_with_thousands_of_claims_is_decided_by_the_evidence():
    """1100 outlets report the event, 900 deny it; the plain product underflows to 0."""
    observations = [1] * 1100 + [0] * 900
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, len(observations))
    event_id = _add_event(conn, outlet_ids, observations)
    conn.commit()
    em = OnlineEM(outlet_ids, conn=conn)
    assert em.e_step_batch([event_id])["posteriors"][event_id][1] > 0.99

    claims = [
        {"outlet_id": o, "observation": x, "certainty": 1.0}
        for o, x in zip(outlet_ids, observations)
    ]
    assert em.e_step_batch([{"event_id": event_id, "claims": claims}])[event_id][1] > 0.99


def test_batch_log_likelihood_sums_out_the_latent_state():
    """batch_ll is sum over events of log(sum over states of prior * product of claims)."""
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, 3)
    observations = [[1, 1, 0], [0, 0, None], [1, None, 1]]
    events = [_add_event(conn, outlet_ids, obs, certainty=0.8) for obs in observations]
    conn.commit()
    em = OnlineEM(outlet_ids, conn=conn)
    em.pi = 0.3
    em.sens = dict(zip(outlet_ids, [0.9, 0.6, 0.7]))
    em.spec = dict(zip(outlet_ids, [0.8, 0.75, 0.55]))

    expected = 0.0
    for obs in observations:
        total = 0.0
        for state, prior in ((0, 0.7), (1, 0.3)):
            p = prior
            for outlet_id, x in zip(outlet_ids, obs):
                if x is None:
                    continue
                accuracy = em.sens[outlet_id] if state else em.spec[outlet_id]
                correct = 0.8 * accuracy + 0.2 * 0.5
                p *= correct if x == state else 1 - correct
            total += p
        expected += np.log(total)

    result = em.e_step_batch(events)
    assert result["batch_ll"] == pytest.approx(expected, abs=1e-9)

    em.accumulate(result["batch_stats"], 0)
    trace = conn.execute("SELECT ll_trace_json FROM em_state WHERE id = 1").fetchone()[0]
    assert json.loads(trace) == [result["batch_ll"]]


def test_n_obs_counts_claims_about_events_that_did_not_happen():
    """n_obs is the certainty-weighted claim count, whatever state the event is in."""
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, 3)
    events = [_add_event(conn, outlet_ids, [0, 0, 0], certainty=0.8) for _ in range(5)]
    conn.commit()
    stats = OnlineEM(outlet_ids, conn=conn).e_step_batch(events)["batch_stats"]
    for o in outlet_ids:
        assert stats[o]["n_obs"] == pytest.approx(5 * 0.8)


def test_resume_from_the_database_equals_an_uninterrupted_run():
    rng = np.random.default_rng(5)
    sens, spec = rng.uniform(0.55, 0.95, 6), rng.uniform(0.55, 0.95, 6)
    runs = []
    for split in (None, 96):
        conn, outlet_ids, event_ids, _ = _planted_stream(5, sens, spec, n_events=200)
        em = OnlineEM(outlet_ids, conn=conn)
        if split:
            _train(em, event_ids[:split], batch_size=8)
            em = OnlineEM(outlet_ids, conn=conn)
            _train(em, event_ids[split:], batch_size=8)
        else:
            _train(em, event_ids, batch_size=8)
        snapshots = conn.execute(
            "SELECT batch, outlet_id, reliability FROM reliability_snapshot ORDER BY batch, outlet_id"
        ).fetchall()
        batches_seen = conn.execute("SELECT batches_seen FROM em_state").fetchone()[0]
        runs.append((em.sens, em.spec, em.pi, em.params(), em.ll_trace, snapshots, batches_seen))
        conn.close()
    assert runs[0] == runs[1]
    assert runs[0][-1] == 25


def test_sensitivity_and_specificity_are_not_confused():
    """
    Five outlets report nearly every true event but also many false ones, five are the
    other way round. Bias is sens - spec.
    """
    sens = np.array([0.95] * 5 + [0.6] * 5)
    spec = sens[::-1]
    estimates = {"sens": [], "spec": [], "bias": []}
    for seed in range(10):
        conn, outlet_ids, event_ids, _ = _planted_stream(seed, sens, spec, coverage=0.8)
        em = OnlineEM(outlet_ids, conn=conn)
        _train(em, event_ids, batch_size=20)
        params = em.params()
        for name, values in estimates.items():
            values.append([params[o][name] for o in outlet_ids])
        conn.close()
    mean = {name: np.mean(values, axis=0) for name, values in estimates.items()}
    assert mean["sens"] == pytest.approx(sens, abs=0.07)
    assert mean["spec"] == pytest.approx(spec, abs=0.07)
    assert mean["bias"] == pytest.approx(sens - spec, abs=0.12)


def test_late_batches_move_the_estimate_less_than_early_ones():
    """The step size must shrink, or the estimate keeps following the last batch."""
    accuracy_param = np.full(6, 0.8)
    early, late = [], []
    for seed in range(5):
        conn, outlet_ids, event_ids, _ = _planted_stream(seed, accuracy_param, accuracy_param)
        em = OnlineEM(outlet_ids, conn=conn)
        path = []
        for t in range(50):
            em.accumulate(em.e_step_batch(event_ids[8 * t : 8 * t + 8])["batch_stats"], t)
            path.append([em.params()[o]["reliability"] for o in outlet_ids])
        moves = np.abs(np.diff(path, axis=0)).mean(axis=1)
        early.append(moves[1:11].mean())
        late.append(moves[-10:].mean())
        assert np.isfinite(path).all() and np.min(path) >= 0 and np.max(path) <= 1
        conn.close()
    assert np.mean(late) < np.mean(early) / 2


@pytest.mark.parametrize("true_state", [0, 1])
def test_anchor_overrules_claims_loaded_from_the_database(true_state):
    conn = connect(":memory:")
    outlet_ids = _add_outlets(conn, 5)
    event_id = _add_event(conn, outlet_ids, [1 - true_state] * 5)
    conn.execute("INSERT INTO anchor (event_id, true_state) VALUES (?, ?)", (event_id, true_state))
    conn.commit()
    em = OnlineEM(outlet_ids, conn=conn)
    result = em.e_step_batch([event_id])
    assert result["posteriors"][event_id][true_state] == pytest.approx(0.99)
    # Every claim is counted as an error of its outlet
    error = "exp_fn" if true_state else "exp_fp"
    for o in outlet_ids:
        assert result["batch_stats"][o][error] == pytest.approx(0.99)
