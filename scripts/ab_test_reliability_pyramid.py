"""
A/B test: naive-count vs reliability-weighted pyramid scoring on real US headlines.

Design, answering the 5 findings of the earlier single-event proof of concept's
review:

  1. Reference panel: outlets with an external MBFC "fact: high" rating are held
     out of reliability estimation and used only as a proxy target. The panel is
     made of Outlets, so it is NOT an Anchor in the sense of CONTEXT.md (an
     Anchor comes from a fact-check dataset). The JSON keys keep the word
     "anchor" only so that the committed PR #40 result file stays readable.
  2. Observation coding: a claim row exists only if the outlet published an
     article aligned to the event, so silence is never coded as 0. The 0/1
     value itself IS keyword-coded: `stapled.ingest.us_headlines` stores
     "not-occurred" when the headline contains a negation word.
  3. Circularity: reliability is fit by EM on TRAIN events without panel
     outlets, then applied unchanged to disjoint TEST events.
  4. Target: each scheme is compared with the panel's majority on the same
     event, not with the other scheme.
  5. Units are the pipeline's aligned events, not hand-picked sub-claims.

The unit that votes is the article, as in the batch EM (`stapled.infer.em`):
an outlet with three aligned articles votes three times, and syndicated copies
are not collapsed.

This is a proxy test, not a truth oracle: it measures agreement with a panel of
outlets.
"""

import argparse
import csv
import json
import random
import sqlite3
from pathlib import Path

import numpy as np
from bootstrap_contested_mae import analyze_contested, contested

from stapled.infer.em import _run_em_single
from stapled.infer.model import RunConfig

SEED = 42
TRAIN_FRACTION = 0.7
MIN_NON_PANEL_OUTLETS = 2
UNSEEN_WEIGHT = 0.5  # chance level: the outlet has no claim in the train split


def load_real_claims(conn: sqlite3.Connection) -> dict[int, list[dict]]:
    """Same semantics as em._load_claims_by_event(is_real=True): a row only
    exists if that outlet published an article aligned to the event."""
    query = """
        SELECT c.event_id, a.outlet_id,
               CASE WHEN NOT c.action LIKE 'not-%' THEN 1 ELSE 0 END AS observation,
               c.certainty
        FROM claim c
        JOIN article a ON c.article_id = a.id
        WHERE a.corpus_id IS NULL AND c.event_id IS NOT NULL
        ORDER BY c.event_id, c.id
    """
    claims_by_event: dict[int, list[dict]] = {}
    for event_id, outlet_id, obs, certainty in conn.execute(query).fetchall():
        claims_by_event.setdefault(event_id, []).append(
            {"outlet_id": outlet_id, "observation": obs, "certainty": certainty or 0.5}
        )
    return claims_by_event


def get_panel_outlets(conn: sqlite3.Connection, panel_csvs: list[str] | None = None) -> set[int]:
    """Outlets rated MBFC fact='high': from outlet_external_label, or from CSV files
    with `outlet` and `fact` columns (such as results/e4_external.csv)."""
    if panel_csvs:
        high = set()
        for path in panel_csvs:
            with open(path, newline="") as f:
                high |= {r["outlet"] for r in csv.DictReader(f) if r["fact"] == "high"}
    else:
        high = {
            r[0]
            for r in conn.execute("SELECT domain FROM outlet_external_label WHERE fact = 'high'")
        }
    return {oid for oid, name in conn.execute("SELECT id, name FROM outlet") if name in high}


def _outlets(claims: list[dict]) -> set[int]:
    return {c["outlet_id"] for c in claims}


def eligible_events(
    claims_by_event: dict[int, list[dict]], panel: set[int]
) -> dict[int, list[dict]]:
    """Events with at least one panel outlet and at least two DISTINCT other outlets.

    Counting claims instead of outlets would let one outlet with two articles
    pass as corroboration."""
    return {
        eid: claims
        for eid, claims in claims_by_event.items()
        if _outlets(claims) & panel and len(_outlets(claims) - panel) >= MIN_NON_PANEL_OUTLETS
    }


def split_events(event_ids, seed: int) -> tuple[set[int], set[int]]:
    """Seeded, disjoint train/test split of event ids."""
    ids = sorted(event_ids)
    random.Random(seed).shuffle(ids)
    cut = int(len(ids) * TRAIN_FRACTION)
    return set(ids[:cut]), set(ids[cut:])


def fit_reliability(
    train_claims: dict[int, list[dict]], restarts: int = 5
) -> tuple[dict[int, float], dict]:
    """Per-outlet (sensitivity + specificity) / 2 from EM, plus fit diagnostics."""
    outlets = sorted({o for claims in train_claims.values() for o in _outlets(claims)})
    outlet_idx = {o: i for i, o in enumerate(outlets)}
    config = RunConfig(max_iter=200, tol=1e-6, restarts=restarts, concentration_threshold=0.9)

    runs = [
        _run_em_single(train_claims, outlets, outlet_idx, config, seed=SEED + r)
        for r in range(config.restarts)
    ]
    usable = [r for r in runs if r["status"] != "degenerate"]
    if not usable:
        raise ValueError("every EM restart on the train split was degenerate")
    best = max(usable, key=lambda r: r["log_likelihood"])

    reliability = (best["sens"] + best["spec"]) / 2
    # The EM only orients its two classes by mean reliability >= 0.5. If the
    # fitted states mostly contradict the train majority, the weights point the
    # wrong way, so report the agreement instead of assuming it.
    agreement = np.mean(
        [
            (best["posteriors"][eid][1] >= 0.5)
            == (np.mean([c["observation"] for c in claims]) >= 0.5)
            for eid, claims in train_claims.items()
        ]
    )
    diagnostics = {
        "train_em_status": best["status"],
        "train_em_iterations": best["iterations"],
        "n_distinct_restart_fits": len({r["sens"].tobytes() + r["spec"].tobytes() for r in runs}),
        "train_mean_reliability": float(reliability.mean()),
        "train_state_majority_agreement": float(agreement),
    }
    return {o: float(reliability[i]) for o, i in outlet_idx.items()}, diagnostics


def score_event(claims: list[dict], panel: set[int], reliability: dict[int, float]) -> dict | None:
    """Both scores and the panel label for one test event; None if the panel is tied."""
    panel_claims = [c for c in claims if c["outlet_id"] in panel]
    other_claims = [c for c in claims if c["outlet_id"] not in panel]
    panel_mean = float(np.mean([c["observation"] for c in panel_claims]))
    if panel_mean == 0.5:
        return None
    obs = [c["observation"] for c in other_claims]
    weights = [reliability.get(c["outlet_id"], UNSEEN_WEIGHT) for c in other_claims]
    return {
        "n_non_anchor": len(other_claims),
        "n_non_anchor_outlets": len(_outlets(other_claims)),
        "n_unseen_outlets": len(_outlets(other_claims) - reliability.keys()),
        "n_anchor": len(panel_claims),
        "anchor_label": int(panel_mean > 0.5),
        "naive_score": float(np.mean(obs)),
        "reliability_score": float(sum(w * o for w, o in zip(weights, obs)) / sum(weights)),
    }


def accuracy(rows: list[dict], key: str) -> float:
    """Thresholded accuracy; a score of exactly 0.5 predicts nothing and earns half credit."""
    return float(
        np.mean(
            [0.5 if r[key] == 0.5 else float((r[key] > 0.5) == r["anchor_label"]) for r in rows]
        )
    )


def run_split(
    claims_by_event: dict[int, list[dict]], panel: set[int], seed: int = SEED, restarts: int = 5
) -> dict:
    """One seeded train/test split: fit weights, score test events, summarise."""
    eligible = eligible_events(claims_by_event, panel)
    train_ids, test_ids = split_events(eligible, seed)
    train_claims = {
        eid: [c for c in eligible[eid] if c["outlet_id"] not in panel] for eid in sorted(train_ids)
    }
    reliability, diagnostics = fit_reliability(train_claims, restarts)

    scored = {eid: score_event(eligible[eid], panel, reliability) for eid in sorted(test_ids)}
    rows = [{"event_id": eid, **row} for eid, row in scored.items() if row is not None]
    if not rows:
        raise ValueError("no test event could be scored against the panel")
    test_outlets = {o for eid in test_ids for o in _outlets(eligible[eid]) - panel}

    labels = np.array([r["anchor_label"] for r in rows])
    summary = {
        "split_seed": seed,
        "n_eligible_events": len(eligible),
        "n_train_events": len(train_claims),
        "n_test_events": len(rows),
        "n_test_events_dropped_panel_tie": len(scored) - len(rows),
        "n_train_outlets": len(reliability),
        "n_anchor_outlets": len(panel),
        "n_test_outlets": len(test_outlets),
        "n_test_outlets_unseen_in_train": len(test_outlets - reliability.keys()),
        **diagnostics,
        "naive_mae_vs_anchor": _mae(rows, "naive_score"),
        "reliability_mae_vs_anchor": _mae(rows, "reliability_score"),
        "naive_accuracy_vs_anchor": accuracy(rows, "naive_score"),
        "reliability_accuracy_vs_anchor": accuracy(rows, "reliability_score"),
        # Base rate: a constant prediction of 1 has this MAE and 1 minus this accuracy.
        "always_one_mae_vs_anchor": float(np.mean(1 - labels)),
    }
    return {"summary": summary, "per_event": rows}


def _mae(rows: list[dict], key: str) -> float:
    return float(np.mean([abs(r[key] - r["anchor_label"]) for r in rows]))


def run_split_seeds(
    claims_by_event: dict[int, list[dict]], panel: set[int], seeds: list[int], restarts: int = 5
) -> dict:
    """Repeat the test over split seeds and describe the spread of the contested improvement.

    Every split draws from the same events, so the seeds are NOT independent
    samples: the shares below describe sensitivity to the split, not evidence
    that adds up."""
    splits, event_seeds = [], {}
    for seed in seeds:
        result = run_split(claims_by_event, panel, seed, restarts)
        for row in contested(result["per_event"]):
            event_seeds[row["event_id"]] = event_seeds.get(row["event_id"], 0) + 1
        splits.append({**result["summary"], "contested": analyze_contested(result["per_event"])})

    means = [s["contested"]["mean_improvement"] for s in splits]
    intervals = [s["contested"]["percentile_interval"] for s in splits]
    n_above = sum(low > 0 for low, _ in intervals)
    n_below = sum(high < 0 for _, high in intervals)
    return {
        "aggregate": {
            "n_splits": len(splits),
            "mean_improvement_min_q25_median_q75_max": np.quantile(
                means, [0, 0.25, 0.5, 0.75, 1]
            ).tolist(),
            "n_mean_above_zero": sum(m > 0 for m in means),
            "n_interval_above_zero": n_above,
            "n_interval_below_zero": n_below,
            "n_interval_straddling_zero": len(splits) - n_above - n_below,
            "n_distinct_contested_events": len(event_seeds),
            "mean_seeds_per_contested_event": float(np.mean(list(event_seeds.values()))),
        },
        "splits": splits,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--db", default="stapled.db", help="aligned database")
    parser.add_argument("--out", required=True, help="result JSON; must not exist yet")
    parser.add_argument("--seed", type=int, default=SEED, help="first split seed")
    parser.add_argument("--n-splits", type=int, default=1, help="number of consecutive seeds")
    parser.add_argument("--restarts", type=int, default=5, help="EM restarts per split")
    parser.add_argument("--note", help="free text stored in the result, such as what the run is not")
    parser.add_argument("--panel-csv", nargs="+", help="read fact ratings from these CSV files")
    args = parser.parse_args()

    out_path = Path(args.out)
    if out_path.exists():
        parser.error(f"{out_path} exists; choose a new path so that no result is overwritten")

    conn = sqlite3.connect(args.db)
    claims, panel = load_real_claims(conn), get_panel_outlets(conn, args.panel_csv)
    if args.n_splits > 1:
        seeds = list(range(args.seed, args.seed + args.n_splits))
        result = run_split_seeds(claims, panel, seeds, args.restarts)
    else:
        result = run_split(claims, panel, args.seed, args.restarts)
    names = dict(conn.execute("SELECT id, name FROM outlet"))
    result = {
        "note": args.note,
        "em_restarts": args.restarts,
        "n_events": len(claims),
        "panel_outlets": sorted(names[o] for o in panel),
        **result,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result.get("aggregate") or result["summary"], indent=2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
