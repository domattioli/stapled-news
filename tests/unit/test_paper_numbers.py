"""The paper and the web pages state the numbers that the stored result files give."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from statistics import mean

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAPER = ("paper/PAPER.md", "docs/paper.html")
PAGES = (*PAPER, "docs/results.html")
SEEDS = range(42, 52)


def _rows(name):
    with open(ROOT / "results" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _runs(experiment):
    paths = (ROOT / f"results/rerun_m1/{experiment}/seed_{s}/manifest.json" for s in SEEDS)
    return [json.loads(p.read_text(encoding="utf-8"))[-1]["metrics"] for p in paths]


def _text(page):
    return " ".join((ROOT / page).read_text(encoding="utf-8").split()).replace("k = ", "k=")


def _signed(value):
    return f"{value + 0.0:.2f}".replace("-0.00", "0.00").replace("-", "−")


def _interval(runs, key):
    low, high = (mean(r[f"{key}_ci_{side}"] for r in runs) for side in ("lower", "upper"))
    return f"CI [{_signed(low)}, {_signed(high)}]"


def _e3b_auc():
    def one(rows):
        real = [float(r["reliability"]) for r in rows if float(r["fake_share"]) < 0.5]
        fake = [float(r["reliability"]) for r in rows if float(r["fake_share"]) >= 0.5]
        points = sum((a > b) + (a == b) / 2 for a in real for b in fake)  # a tie is one half
        return points / (len(real) * len(fake))

    return mean(one(_rows(f"rerun_m1/e3b/seed_{s}/e3b_fnn.csv")) for s in SEEDS)


def _e6_auc():
    aucs = {}
    for s in SEEDS:
        for r in _rows(f"rerun_m1/e6/seed_{s}/e6_anchoring.csv"):
            aucs.setdefault(int(r["budget"]), []).append(float(r["auc"]))
    return {budget: mean(values) for budget, values in aucs.items()}


def _e2_rho(mode, dedup, multiplicity):
    return mean(
        float(r["rho"]) for r in _rows("e2_syndication.csv")
        if (r["mode"], r["dedup"], int(r["multiplicity"])) == (mode, dedup, multiplicity)
    )


@pytest.mark.parametrize("page", PAGES)
def test_e2_perturbed_copies(page):
    text = _text(page)
    for m in (10, 20):
        assert f"{_signed(_e2_rho('perturbed', 'True', m))} (m={m})" in text
    exact = [_e2_rho("exact", "True", m) for m in (1, 2, 5, 10, 20)]
    assert f"{min(exact):.2f}–{max(exact):.2f}" in text


@pytest.mark.parametrize("page", PAPER)
def test_e2_without_dedup(page):
    for m in (1, 2, 5, 10, 20):
        assert f"{_signed(_e2_rho('exact', 'False', m))} (m={m})" in _text(page)


@pytest.mark.parametrize("page", PAGES)
def test_e3_mean_of_the_synthetic_sources(page):
    off, on = (
        mean(float(r["reliability"]) for r in _rows("e3_isot.csv") if (r["dedup"], r["is_real"]) == (d, "0"))
        for d in "01"
    )
    assert f"mean {off:.2f} → {on:.2f}" in _text(page)


@pytest.mark.parametrize("page", PAGES)
def test_e3b(page):
    runs = _runs("e3b")
    p_values = [r["spearman_pval"] for r in runs]
    assert min(p_values) > 0.05
    text = _text(page)
    assert f"ρ = {_signed(mean(r['spearman_rho'] for r in runs))}" in text
    assert f"p between {min(p_values):.2f} and {max(p_values):.2f}" in text
    assert f"AUC = {_e3b_auc():.2f}" in text
    assert f"{runs[0]['n_outlets_scored']} outlets" in text


@pytest.mark.parametrize("page", PAGES)
def test_e4(page):
    text = _text(page)
    for experiment, outlets in (("e4", 22), ("e4_uci", 207)):
        runs = _runs(experiment)
        assert {r["n_outlets_joined"] for r in runs} == {outlets}
        assert f"ρ = {_signed(mean(r['spearman_fact'] for r in runs))}" in text
        assert _interval(runs, "spearman_fact") in text
    assert f"ρ = {_signed(mean(r['spearman_bias_abs'] for r in runs))}" in text
    assert _interval(runs, "spearman_bias_abs") in text
    excluded = sum(r["spearman_fact_ci_lower"] > 0 or r["spearman_fact_ci_upper"] < 0 for r in runs)
    assert f"excludes zero in {excluded} of the 10" in text


@pytest.mark.parametrize("page", PAGES)
def test_e6(page):
    auc = _e6_auc()
    assert auc[800] == 0
    rank = {budget: 1 + 6 * (1 - value) for budget, value in auc.items()}  # one real outlet, six others
    assert f"{rank[2000]:.1f}" == f"{rank[2500]:.1f}"
    text = _text(page)
    assert f"mean rank of {rank[2500]:.1f} at k=2,000 and k=2,500" in text
    assert f"rises to {auc[1200]:.2f} at k=1,200 (41%), {auc[1600]:.2f} at k=1,600" in text
    assert f"{auc[2000]:.2f} at k=2,000" in text


def test_chart_data():
    data = json.loads((ROOT / "docs/data/results.json").read_text(encoding="utf-8"))
    experiments = data["experiments"]
    assert experiments["e3b"]["metrics"]["auc_mostly_fake"] == pytest.approx(_e3b_auc())
    e3 = experiments["e3"]["metrics"]
    assert e3["inversion_flag"] is (e3["auc_dedup_on"] < 0.5)
    assert {p["budget"]: p["auc"] for p in data["e6_curve"]} == pytest.approx(_e6_auc(), abs=1e-4)
    assert len(data["e3b_scatter"]) == 192
    assert len(data["e4_uci_scatter"]) == 207
