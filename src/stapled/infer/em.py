"""Dawid-Skene binary EM inference with degeneracy checks."""

import json
import sqlite3
from datetime import UTC, datetime
from hashlib import sha256

import numpy as np

from stapled.infer.model import RunConfig


def run_em(
    conn: sqlite3.Connection, corpus_id: int, config: RunConfig, is_real: bool = False
) -> int:
    """
    Run EM inference on corpus (synthetic) or real claims (corpus_id=None).
    Returns run_id.
    """
    # Load claims grouped by event
    claims_by_event = _load_claims_by_event(conn, corpus_id, is_real=is_real)

    if not claims_by_event:
        corpus_name = "corpus" if corpus_id else "real claims"
        raise ValueError(f"No claims found for {corpus_name}")

    # For real data, filter to events with >= 2 distinct outlets (single-outlet events lack corroboration signal)
    if is_real:
        claims_by_event_filtered = {}
        for event_id, claims_list in claims_by_event.items():
            outlets = {c['outlet_id'] for c in claims_list}
            if len(outlets) >= 2:
                claims_by_event_filtered[event_id] = claims_list
        claims_by_event = claims_by_event_filtered

        if not claims_by_event:
            raise ValueError("No events with >= 2 distinct outlets in real claims")

    # Get unique outlets
    outlets = set()
    for event_id, claims_list in claims_by_event.items():
        for claim in claims_list:
            outlets.add(claim["outlet_id"])

    outlets = sorted(outlets)
    outlet_idx = {o: i for i, o in enumerate(outlets)}

    # Try multiple restarts
    best_run = None
    best_ll = -np.inf

    for restart_idx in range(config.restarts):
        run = _run_em_single(
            claims_by_event,
            outlets,
            outlet_idx,
            config,
            rng=np.random.default_rng(42 + restart_idx) if restart_idx else None,
        )
        if run and run["log_likelihood"] > best_ll:
            best_ll = run["log_likelihood"]
            best_run = run

    if not best_run:
        raise ValueError("EM failed to produce any valid run")

    # Persist run
    run_id = _persist_run(
        conn,
        corpus_id,
        best_run,
        claims_by_event,
        outlets,
        config,
    )

    return run_id


def _load_claims_by_event(
    conn: sqlite3.Connection, corpus_id: int, is_real: bool = False
) -> dict:
    """
    Load claims grouped by event, with outlet and certainty info.
    If is_real=True, corpus_id is ignored and all unaligned real claims are loaded.
    """
    if is_real:
        query = """
            SELECT c.event_id, a.outlet_id,
                   CASE WHEN c.action LIKE 'not-%' OR c.action IN ('did-not-occur', 'did not occur') THEN 0 ELSE 1 END as observation,
                   c.certainty, c.magnitude_value
            FROM claim c
            JOIN article a ON c.article_id = a.id
            WHERE a.corpus_id IS NULL
            AND c.event_id IS NOT NULL
            ORDER BY c.event_id
        """
        cursor = conn.execute(query)
    else:
        cursor = conn.execute(
            """
            SELECT c.event_id, a.outlet_id,
                   CASE WHEN c.action = 'occurred' THEN 1 ELSE 0 END as observation,
                   c.certainty, c.magnitude_value
            FROM claim c
            JOIN article a ON c.article_id = a.id
            WHERE a.corpus_id = ?
            ORDER BY c.event_id
        """,
            (corpus_id,),
        )

    claims_by_event = {}
    for event_id, outlet_id, obs, certainty, magnitude in cursor.fetchall():
        if event_id not in claims_by_event:
            claims_by_event[event_id] = []
        claims_by_event[event_id].append(
            {
                "outlet_id": outlet_id,
                "observation": obs,
                "certainty": certainty if certainty is not None else 0.5,
                "magnitude": magnitude,
            }
        )

    return claims_by_event


def _run_em_single(
    claims_by_event: dict,
    outlets: list,
    outlet_idx: dict,
    config: RunConfig,
    rng: np.random.Generator | None = None,
) -> dict:
    """
    Run EM from one starting point: agreement with the majority vote, or random when rng is given.
    Returns {status, iterations, log_likelihood, params, posteriors}.
    """
    n_outlets = len(outlets)
    event_ids = list(claims_by_event)
    n_events = len(event_ids)

    # One entry per claim: event position, outlet position, observation, certainty
    claims = [
        (e_idx, outlet_idx[claim["outlet_id"]], claim["observation"], claim["certainty"])
        for e_idx, event_id in enumerate(event_ids)
        for claim in claims_by_event[event_id]
    ]
    event_of, outlet_of, obs = np.array([c[:3] for c in claims], dtype=int).T
    cert = np.array([c[3] for c in claims], dtype=float)

    # The first E-step reads only sens, spec and pi, so these are the starting point
    if rng is None:
        # Agreement with the majority vote per event (a tie counts as state 0); clip to
        # avoid extremes (but allow good outlets to be good)
        majority = (
            np.bincount(event_of, weights=obs, minlength=n_events)
            > np.bincount(event_of, minlength=n_events) / 2
        ).astype(int)
        agreement = np.bincount(outlet_of, weights=obs == majority[event_of]) / np.bincount(outlet_of)
        sens = np.clip(agreement, 0.2, 0.95)
        spec = sens.copy()
    else:
        # Better than chance, so that all restarts give the two states the same meaning
        sens = rng.uniform(0.5, 0.95, n_outlets)
        spec = rng.uniform(0.5, 0.95, n_outlets)

    pi = 0.5  # prior on state=1

    log_likelihoods = []
    previous_ll = -np.inf
    converged = False

    for iteration in range(config.max_iter):
        # E-step: posterior P(state|observations), in log space because the product
        # over a few hundred claims underflows
        log_s0 = np.log(1 - pi) + np.bincount(
            event_of, weights=np.log(_likelihood_obs(obs, 0, sens[outlet_of], spec[outlet_of], cert))
        )
        log_s1 = np.log(pi) + np.bincount(
            event_of, weights=np.log(_likelihood_obs(obs, 1, sens[outlet_of], spec[outlet_of], cert))
        )
        log_evidence = np.logaddexp(log_s0, log_s1)
        p_s0 = np.exp(log_s0 - log_evidence)
        p_s1 = np.exp(log_s1 - log_evidence)

        # M-step: update sensitivity/specificity per outlet, weighted by posterior and certainty
        w_s1 = p_s1[event_of] * cert
        w_s0 = p_s0[event_of] * cert
        sens = _weighted_rate(outlet_of, w_s1, obs == 1, n_outlets)
        spec = _weighted_rate(outlet_of, w_s0, obs == 0, n_outlets)

        # Update prior; an exact 0 or 1 would rule a state out for good
        pi = np.clip(p_s1.mean(), 1e-9, 1 - 1e-9)

        # Log-likelihood of the claims with the latent states summed out
        current_ll = float(log_evidence.sum())
        log_likelihoods.append(current_ll)

        # Check convergence (skip check for first 5 iterations to allow EM to stabilize).
        # The certainty-weighted M-step is not the exact maximizer when certainty < 1, so
        # the likelihood can also approach its limit from above.
        if iteration >= 5 and abs(current_ll - previous_ll) < config.tol:
            converged = True
            break

        previous_ll = current_ll

    # Label-switching fix: the likelihood is the same with the two states swapped. State 1
    # means "reported", so most of the claim weight must agree with the inferred state.
    # Counting claims, not outlets, keeps a crowd of rarely heard contrarians from
    # inverting every event.
    agreeing = np.where(obs == 1, p_s1[event_of], p_s0[event_of]) * cert
    if agreeing.sum() < cert.sum() / 2:
        sens, spec = 1 - spec, 1 - sens
        p_s0, p_s1 = p_s1, p_s0
        pi = 1 - pi

    posteriors = dict(zip(event_ids, np.column_stack([p_s0, p_s1])))

    # Check for degeneracy: concentration of reliability mass
    reliabilities = (sens + spec) / 2
    rel_contribution = reliabilities / (reliabilities.sum() + 1e-10)
    max_contribution = rel_contribution.max()

    if max_contribution > config.concentration_threshold:
        status = "degenerate"
    elif not converged:
        status = "nonconverged"
    else:
        status = "converged"

    return {
        "status": status,
        "iterations": iteration + 1,
        "log_likelihood": current_ll,
        "sens": sens,
        "spec": spec,
        "posteriors": posteriors,
        "pi": pi,
        "ll_trace": log_likelihoods,
    }


def _likelihood_obs(
    obs: np.ndarray, true_state: int, sens: np.ndarray, spec: np.ndarray, cert: np.ndarray
) -> np.ndarray:
    """Compute P(obs | true_state) weighted by certainty, one entry per claim."""
    p_correct = sens if true_state == 1 else spec

    # Certainty as temperature
    p_correct = p_correct * cert + (1 - cert) * 0.5
    # Clip to avoid log(0)
    p_correct = np.clip(p_correct, 1e-9, 1 - 1e-9)
    return np.where(obs == true_state, p_correct, 1 - p_correct)


def _weighted_rate(
    outlet_of: np.ndarray, weights: np.ndarray, hit: np.ndarray, n_outlets: int
) -> np.ndarray:
    """Per outlet: weight of the claims that hit / weight of all its claims, clipped; 0.5 if none."""
    total = np.bincount(outlet_of, weights=weights, minlength=n_outlets)
    hits = np.bincount(outlet_of, weights=weights * hit, minlength=n_outlets)
    rate = np.divide(hits, total, out=np.full(n_outlets, 0.5), where=total > 0)
    return np.clip(rate, 0.01, 0.99)


def _persist_run(
    conn: sqlite3.Connection,
    corpus_id: int,
    run: dict,
    claims_by_event: dict,
    outlets: list,
    config: RunConfig,
) -> int:
    """Persist run and results to DB. Returns run_id."""
    # Compute claim set hash
    claim_ids = []
    for event_id in sorted(claims_by_event.keys()):
        for claim in claims_by_event[event_id]:
            claim_ids.append((event_id, claim["outlet_id"], claim["observation"]))

    claim_set_hash = sha256(
        str(claim_ids).encode()
    ).hexdigest()

    # Insert inference_run
    config_json = json.dumps({
        "max_iter": config.max_iter,
        "tol": config.tol,
        "restarts": config.restarts,
        "concentration_threshold": config.concentration_threshold,
        "ll_trace": [float(x) for x in run.get("ll_trace", [])],
    })

    cursor = conn.execute(
        """
        INSERT INTO inference_run
        (created_at, corpus_id, claim_set_hash, status, iterations, log_likelihood, config_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """,
        (
            datetime.now(UTC).replace(tzinfo=None).isoformat(),
            corpus_id,
            claim_set_hash,
            run["status"],
            run["iterations"],
            run["log_likelihood"],
            config_json,
        ),
    )
    run_id = cursor.lastrowid

    # Insert run_event_result
    for event_id, claims_list in claims_by_event.items():
        inferred_state = int(np.argmax(run["posteriors"][event_id]))
        confidence = run["posteriors"][event_id][inferred_state]

        # Infer magnitude as modal claim value consistent with inferred state
        consistent_magnitudes = []
        for claim in claims_list:
            if claim["observation"] == inferred_state and claim["magnitude"] is not None:
                consistent_magnitudes.append(claim["magnitude"])

        inferred_magnitude = (
            int(np.median(consistent_magnitudes))
            if consistent_magnitudes
            else None
        )

        # Corroboration label
        from stapled.gates import corroboration_label

        corroboration = corroboration_label(conn, event_id)

        # Compute per-outlet weights
        weighting = []
        for o_idx, outlet_id in enumerate(outlets):
            outlet_claims = [c for c in claims_list if c["outlet_id"] == outlet_id]
            if outlet_claims:
                weight = run["posteriors"][event_id][inferred_state]  # Simplified
                reason = f"Outlet reliability: {(run['sens'][o_idx] + run['spec'][o_idx]) / 2:.2f}"
                weighting.append(
                    {
                        "outlet_id": outlet_id,
                        "weight": float(weight),
                        "reason": reason,
                    }
                )

        weighting_json = json.dumps(weighting)

        conn.execute(
            """
            INSERT INTO run_event_result
            (run_id, event_id, inferred_state, inferred_magnitude_bucket, confidence, corroboration, weighting_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            (
                run_id,
                event_id,
                inferred_state,
                inferred_magnitude,
                confidence,
                corroboration,
                weighting_json,
            ),
        )

    # Insert run_outlet_result
    for o_idx, outlet_id in enumerate(outlets):
        est_reliability = (run["sens"][o_idx] + run["spec"][o_idx]) / 2
        est_bias = run["sens"][o_idx] - run["spec"][o_idx]
        est_calibration = 1.0  # Simplified

        conn.execute(
            """
            INSERT INTO run_outlet_result
            (run_id, outlet_id, est_reliability, est_bias, est_calibration)
            VALUES (?, ?, ?, ?, ?)
        """,
            (run_id, outlet_id, est_reliability, est_bias, est_calibration),
        )

    conn.commit()
    return run_id
