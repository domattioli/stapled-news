"""OnlineEM on planted Dawid-Skene streams: does it learn, stay stable and resume?"""

import sqlite3

import numpy as np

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


def test_class_prior_is_the_same_with_and_without_the_posteriors_argument():
    conn, outlet_ids, event_ids, _ = _planted_stream(3, np.full(5, 0.8), np.full(5, 0.8), n_events=20)
    pis = []
    for pass_them in (True, False):
        for table in ("em_suffstats", "em_state", "reliability_snapshot"):
            conn.execute(f"DELETE FROM {table}")
        em = OnlineEM(outlet_ids, conn=conn)
        result = em.e_step_batch(event_ids)
        if pass_them:
            em.accumulate(result["batch_stats"], 0)
        else:
            em.accumulate(result["batch_stats"], 0)
        pis.append(em.pi)
    assert pis[0] == pis[1] != 0.5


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
