"""Bootstrap interval for the error gap between two scores on contested events.

Input: the ``per_event`` rows written by ``scripts/ab_test_reliability_pyramid.py``.
Per event, the improvement is

    d = |naive_score - anchor_label| - |reliability_score - anchor_label|

so d > 0 means that reliability weighting landed closer to the reference panel.
An event is contested when ``0 < naive_score < 1``. On a unanimous event both
scores are equal by construction, so d is zero and carries no information.

The primary result is the paired percentile bootstrap interval of mean(d) over
contested events. The BCa interval and the sign-flip p-value are checks, because
the subgroup is small and skewed. The interval is conditional on one train/test
split and one set of fitted weights: it does not cover split-seed variance.

Usage: python scripts/bootstrap_contested_mae.py
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import stats

SEED = 42
N_RESAMPLES = 20_000
CONFIDENCE = 0.95
TIE_TOLERANCE = 1e-12  # float noise in a weighted mean is not a change


def improvements(rows: list[dict]) -> np.ndarray:
    """Per-event reduction in absolute error; positive favours reliability weighting."""
    return np.array(
        [
            abs(r["naive_score"] - r["anchor_label"])
            - abs(r["reliability_score"] - r["anchor_label"])
            for r in rows
        ],
        dtype=float,
    )


def contested(rows: list[dict]) -> list[dict]:
    """Rows on which the outlets disagree: 0 < naive_score < 1."""
    return [r for r in rows if 0 < r["naive_score"] < 1]


def percentile_interval(
    d: np.ndarray,
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
    confidence: float = CONFIDENCE,
) -> tuple[float, float]:
    """Percentile bootstrap interval of mean(d), resampling events with replacement."""
    if len(d) == 0:
        raise ValueError("no events to resample: the subgroup is empty")
    rng = np.random.default_rng(seed)
    means = d[rng.integers(0, len(d), size=(n_resamples, len(d)))].mean(axis=1)
    tail = (1 - confidence) / 2
    low, high = np.quantile(means, [tail, 1 - tail])
    return float(low), float(high)


def bca_interval(
    d: np.ndarray,
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
    confidence: float = CONFIDENCE,
) -> tuple[float, float] | None:
    """Bias-corrected and accelerated interval, or None where BCa is undefined."""
    if len(d) < 2 or np.ptp(d) <= TIE_TOLERANCE:
        return None
    ci = stats.bootstrap(
        (d,),
        np.mean,
        n_resamples=n_resamples,
        confidence_level=confidence,
        method="BCa",
        random_state=np.random.default_rng(seed),
    ).confidence_interval
    return float(ci.low), float(ci.high)


def sign_flip_p_value(d: np.ndarray, n_resamples: int = N_RESAMPLES, seed: int = SEED) -> float:
    """Two-sided Monte Carlo p-value for mean(d) = 0 if each d is symmetric around zero."""
    if len(d) == 0:
        raise ValueError("no events to permute: the subgroup is empty")
    rng = np.random.default_rng(seed)
    signs = rng.choice([-1.0, 1.0], size=(n_resamples, len(d)))
    hits = np.sum(np.abs((signs * d).mean(axis=1)) >= abs(d.mean()) - TIE_TOLERANCE)
    return float((hits + 1) / (n_resamples + 1))


def analyze(rows: list[dict], n_resamples: int = N_RESAMPLES, seed: int = SEED) -> dict:
    """Mean improvement, interval, checks and single-event influence for these rows."""
    d = improvements(rows)
    low, high = percentile_interval(d, n_resamples, seed)
    result = {
        "n": len(d),
        "mean_improvement": float(d.mean()),
        "percentile_interval": [low, high],
        "bca_interval": bca_interval(d, n_resamples, seed),
        "sign_flip_p_value": sign_flip_p_value(d, n_resamples, seed),
        "n_improved": int(np.sum(d > TIE_TOLERANCE)),
        "n_worsened": int(np.sum(d < -TIE_TOLERANCE)),
        "n_tied": int(np.sum(np.abs(d) <= TIE_TOLERANCE)),
        "median_improvement": float(np.median(d)),
        "min_improvement": float(d.min()),
        "max_improvement": float(d.max()),
    }
    if len(d) > 1:
        leave_one_out = (d.sum() - d) / (len(d) - 1)
        result["leave_one_out_mean_range"] = [
            float(leave_one_out.min()),
            float(leave_one_out.max()),
        ]
    return result


def analyze_contested(rows: list[dict], n_resamples: int = N_RESAMPLES, seed: int = SEED) -> dict:
    """The primary analysis: ``analyze`` restricted to contested events."""
    subgroup = contested(rows)
    if not subgroup:
        raise ValueError(
            f"no contested events: none of the {len(rows)} rows has 0 < naive_score < 1"
        )
    return analyze(subgroup, n_resamples, seed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", default="results_us/ab_test_reliability_pyramid.json")
    parser.add_argument("--out", default="results_us/bootstrap_contested_mae.json")
    args = parser.parse_args()

    raw = Path(args.rows).read_bytes()
    rows = json.loads(raw)["per_event"]
    subgroup = contested(rows)
    result = {
        "input": args.rows,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "seed": SEED,
        "n_resamples": N_RESAMPLES,
        "confidence": CONFIDENCE,
        "contested": analyze_contested(rows),
        "all_events": analyze(rows),
        # Descriptive only: the label classes are far too small for an interval.
        "contested_mean_by_label": {
            str(label): {"n": len(group), "mean_improvement": float(improvements(group).mean())}
            for label in (0, 1)
            if (group := [r for r in subgroup if r["anchor_label"] == label])
        },
    }
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
