"""Properties of batch EM (run_em) on planted Dawid-Skene data."""

import json

import numpy as np
import pytest

from stapled.db import connect
from stapled.infer.em import run_em
from stapled.infer.model import RunConfig


def _database(events, order=None, names=None):
    """
    Real-mode database (corpus_id NULL).

    events: list of claim lists, each claim (outlet number, observation, certainty).
    order: insertion order of the events. names: insertion order of the outlets.
    Returns (conn, {outlet number: outlet id}, {event number: event id}).
    """
    conn = connect(":memory:")
    numbers = sorted({claim[0] for claims in events for claim in claims})
    outlet_id = {}
    for number in names or numbers:
        outlet_id[number] = conn.execute(
            "INSERT INTO outlet (name) VALUES (?)", (f"outlet {number}",)
        ).lastrowid
    event_id = {}
    for e in order or range(len(events)):
        event_id[e] = conn.execute("INSERT INTO event (label) VALUES ('e')").lastrowid
        for i, (number, obs, certainty) in enumerate(events[e]):
            article_id = conn.execute(
                "INSERT INTO article (outlet_id, url) VALUES (?, ?)",
                (outlet_id[number], f"http://ex.com/{e}/{i}"),
            ).lastrowid
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
                (article_id, event_id[e], "occurred" if obs else "not-occurred", certainty),
            )
    conn.commit()
    return conn, outlet_id, event_id


def _planted_events(seed, n_outlets=8, n_events=40, low=0.55, high=0.95, certainty=None):
    """Returns (events, true states, sens, spec)."""
    rng = np.random.default_rng(seed)
    sens, spec = rng.uniform(low, high, n_outlets), rng.uniform(low, high, n_outlets)
    events, states = [], []
    while len(events) < n_events:
        state = int(rng.random() < 0.5)
        claims = []
        for j in range(n_outlets):
            if rng.random() < 0.7:
                obs = int(rng.random() < (sens[j] if state else 1 - spec[j]))
                claims.append((j, obs, 1.0 if certainty is None else float(rng.uniform(*certainty))))
        if len(claims) >= 2:
            events.append(claims)
            states.append(state)
    return events, np.array(states), sens, spec


def _run(conn, **config):
    """Run real-mode EM; returns (inference_run row as dict, {event id: P(state=1)}, {outlet id: (rel, bias)})."""
    run_id = run_em(conn, None, RunConfig(**config), is_real=True)
    status, iterations, ll, config_json = conn.execute(
        "SELECT status, iterations, log_likelihood, config_json FROM inference_run WHERE id = ?",
        (run_id,),
    ).fetchone()
    p1 = {
        event: confidence if state == 1 else 1 - confidence
        for event, state, confidence in conn.execute(
            "SELECT event_id, inferred_state, confidence FROM run_event_result WHERE run_id = ?",
            (run_id,),
        )
    }
    outlets = {
        outlet: (reliability, bias)
        for outlet, reliability, bias in conn.execute(
            "SELECT outlet_id, est_reliability, est_bias FROM run_outlet_result WHERE run_id = ?",
            (run_id,),
        )
    }
    run = {"status": status, "iterations": iterations, "ll": ll, "trace": json.loads(config_json)["ll_trace"]}
    return run, p1, outlets


def test_log_likelihood_never_decreases():
    """With certainty 1 the updates are exact EM, so every step must gain likelihood."""
    for seed in range(20):
        conn, _, _ = _database(_planted_events(seed)[0])
        run, _, _ = _run(conn, restarts=1)
        assert np.diff(run["trace"]).min() > -1e-9, seed
        conn.close()


def test_reported_log_likelihood_is_that_of_the_claims():
    """Recompute sum over events of log(sum over states) from the stored estimates."""
    events, _, _, _ = _planted_events(3, certainty=(0.5, 1.0))
    conn, outlet_id, _ = _database(events)
    run, p1, outlets = _run(conn, restarts=1, tol=1e-12, max_iter=2000)
    pi = np.mean(list(p1.values()))
    expected = 0.0
    for claims in events:
        total = 0.0
        for state, prior in ((0, 1 - pi), (1, pi)):
            p = prior
            for number, obs, certainty in claims:
                reliability, bias = outlets[outlet_id[number]]
                accuracy = reliability + bias / 2 if state else reliability - bias / 2
                correct = certainty * accuracy + (1 - certainty) * 0.5
                p *= correct if obs == state else 1 - correct
            total += p
        expected += np.log(total)
    assert run["ll"] == pytest.approx(expected, abs=1e-6)


def test_settled_runs_are_reported_as_converged():
    """No planted corpus needs more than the default 200 iterations."""
    statuses = []
    for seed in range(25):
        conn, _, _ = _database(_planted_events(seed)[0])
        statuses.append(_run(conn, restarts=1)[0]["status"])
        conn.close()
    assert statuses == ["converged"] * 25


def test_low_certainty_runs_converge():
    """
    The certainty-weighted M-step is not the exact maximizer when certainty < 1, so
    the likelihood can reach its limit from above. That is convergence too.
    """
    statuses = []
    for seed in range(25):
        conn, _, _ = _database(_planted_events(seed, certainty=(0.05, 1.0))[0])
        statuses.append(_run(conn, restarts=1, max_iter=1000)[0]["status"])
        conn.close()
    assert statuses == ["converged"] * 25


def test_event_with_thousands_of_claims_is_decided_by_the_evidence():
    """1100 reports against 900 denials; the plain product underflows for both states."""
    events, _, _, _ = _planted_events(1, n_outlets=10, low=0.85, high=0.95)
    big = [(j, 1, 1.0) for j in range(10)] * 110 + [(j, 0, 1.0) for j in range(10)] * 90
    conn, _, event_id = _database([*events, big])
    _, p1, _ = _run(conn, restarts=1)
    assert p1[event_id[len(events)]] > 0.99


def test_restarts_explore_different_starting_points():
    """
    On corpus 17 the majority-vote start stops in a local optimum. More restarts must
    find a better one, and must never return a worse one.
    """
    gains = []
    for seed in range(20):
        lls = []
        for restarts in (1, 5):
            conn, _, _ = _database(_planted_events(seed)[0])
            lls.append(_run(conn, restarts=restarts)[0]["ll"])
            conn.close()
        gains.append(lls[1] - lls[0])
    assert min(gains) >= 0, gains
    assert gains[17] > 0.5, gains


def test_restarts_are_reproducible():
    results = []
    for _ in range(2):
        conn, _, _ = _database(_planted_events(17)[0])
        results.append(_run(conn, restarts=5))
        conn.close()
    assert results[0] == results[1]


def test_order_of_outlets_and_events_does_not_matter():
    events, _, _, _ = _planted_events(4, certainty=(0.5, 1.0))
    rng = np.random.default_rng(0)
    results = []
    for order, names in (
        (list(range(len(events))), list(range(8))),
        (rng.permutation(len(events)).tolist(), rng.permutation(8).tolist()),
    ):
        conn, outlet_id, event_id = _database(events, order=order, names=names)
        run, p1, outlets = _run(conn, restarts=1)
        results.append(
            [run["ll"]]
            + [p1[event_id[e]] for e in range(len(events))]
            + [value for j in range(8) for value in outlets[outlet_id[j]]]
        )
        conn.close()
    assert results[0] == pytest.approx(results[1], abs=1e-9)


def test_rare_contrarian_outlets_do_not_invert_the_states():
    """
    Three good outlets cover every event, eight contrarians one event in ten. Most
    outlets are unreliable, but most claims are right, so the states must not swap.
    """
    rng = np.random.default_rng(0)
    events, states = [], []
    for _ in range(200):
        state = int(rng.random() < 0.6)
        claims = [(j, state if rng.random() < 0.95 else 1 - state, 1.0) for j in range(3)]
        claims += [
            (j, 1 - state if rng.random() < 0.9 else state, 1.0)
            for j in range(3, 11)
            if rng.random() < 0.1
        ]
        events.append(claims)
        states.append(state)
    conn, outlet_id, event_id = _database(events)
    _, p1, outlets = _run(conn, restarts=1)
    inferred = [p1[event_id[e]] > 0.5 for e in range(len(events))]
    assert np.mean(np.array(inferred) == np.array(states)) > 0.95
    reliability = [outlets[outlet_id[j]][0] for j in range(11)]
    assert min(reliability[:3]) > 0.8
    assert max(reliability[3:]) < 0.5


@pytest.mark.parametrize("seed", [2, 16, 18])
def test_swapped_solution_is_turned_round_as_a_whole(seed):
    """
    On these corpora EM ends with state 1 meaning "not reported". Afterwards the states
    must agree with most claims, and must still be the posteriors that the stored
    sensitivity and specificity give.
    """
    events, _, _, _ = _planted_events(seed, low=0.1)
    conn, outlet_id, event_id = _database(events)
    _, p1, outlets = _run(conn, restarts=1, tol=1e-12, max_iter=5000)

    agreeing = [obs == (p1[event_id[e]] > 0.5) for e, claims in enumerate(events) for _, obs, _ in claims]
    assert np.mean(agreeing) > 0.5

    pi = np.mean(list(p1.values()))
    for e, claims in enumerate(events):
        odds = pi / (1 - pi)
        for number, obs, _ in claims:
            reliability, bias = outlets[outlet_id[number]]
            sens, spec = reliability + bias / 2, reliability - bias / 2
            odds *= sens / (1 - spec) if obs else (1 - sens) / spec
        assert odds / (1 + odds) == pytest.approx(p1[event_id[e]], abs=1e-3)


def test_claims_without_an_event_are_ignored():
    events, _, _, _ = _planted_events(4)
    results = []
    for extra in (False, True):
        conn, outlet_id, _ = _database(events)
        if extra:
            for i, outlet in enumerate(outlet_id.values()):
                article_id = conn.execute(
                    "INSERT INTO article (outlet_id, url) VALUES (?, ?)", (outlet, f"http://ex.com/x{i}")
                ).lastrowid
                conn.execute(
                    "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, NULL, 'occurred', 1.0)",
                    (article_id,),
                )
        results.append(_run(conn, restarts=1))
        conn.close()
    assert results[0] == results[1]


def test_missing_certainty_means_one_half_and_zero_means_no_evidence():
    """NULL is unknown; 0 is a claim that says nothing, as in OnlineEM."""
    events, states, _, _ = _planted_events(4, certainty=(0.5, 1.0))
    posteriors = {}
    for certainty in (None, 0.5, 0.0, "absent"):
        # Outlet 0 reports every true state, with the certainty under test
        corpus = [
            [claim for claim in claims if claim[0] != 0]
            + ([] if certainty == "absent" else [(0, int(state), certainty)])
            for claims, state in zip(events, states)
        ]
        corpus = [claims for claims in corpus if len([c for c in claims if c[0] != 0]) >= 2]
        conn, _, event_id = _database(corpus)
        _, p1, _ = _run(conn, restarts=1)
        posteriors[certainty] = [p1[event_id[e]] for e in range(len(corpus))]
        conn.close()
    assert posteriors[None] == posteriors[0.5]
    assert posteriors[0.0] == pytest.approx(posteriors["absent"], abs=1e-3)
    assert posteriors[0.5] != pytest.approx(posteriors["absent"], abs=1e-3)


def test_real_claims_are_read_as_online_em_reads_them():
    """'did-not-occur' is a denial, and a claim without an action is a report."""
    events = [[(0, 1, 1.0), (1, 1, 1.0), (2, 1, 1.0)] for _ in range(2)]
    for action, state in (("did-not-occur", 0), ("not-occurred", 0), (None, 1), ("occurred", 1)):
        conn, _, event_id = _database(events)
        conn.execute("UPDATE claim SET action = ? WHERE event_id = ?", (action, event_id[0]))
        _, p1, _ = _run(conn, restarts=1)
        assert (p1[event_id[0]] > 0.5) == bool(state), action
        conn.close()


def test_sensitivity_and_specificity_are_not_confused():
    """
    Four outlets report nearly every true event but also many false ones (sens 0.95,
    spec 0.6), four are the other way round. est_bias is sens - spec.
    """
    planted = np.array([0.35] * 4 + [-0.35] * 4)
    errors = []
    for seed in range(10):
        rng = np.random.default_rng(seed)
        events = []
        for _ in range(400):
            state = rng.random() < 0.5
            p_report = np.where(planted > 0, 0.95, 0.6) if state else np.where(planted > 0, 0.4, 0.05)
            events.append([(j, int(rng.random() < p_report[j]), 1.0) for j in range(8)])
        conn, outlet_id, _ = _database(events)
        _, _, outlets = _run(conn, restarts=1)
        errors.append(np.array([outlets[outlet_id[j]][1] for j in range(8)]) - planted)
        conn.close()
    assert np.abs(np.mean(errors, axis=0)).max() < 0.05, np.mean(errors, axis=0)
    assert np.abs(errors).max() < 0.3
