"""The paper and the results page state the numbers that the stored result files give."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from statistics import mean

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ("paper/PAPER.md", "docs/paper.html", "docs/results.html")


def _rows(name):
    with open(ROOT / "results" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _text(page):
    return " ".join((ROOT / page).read_text(encoding="utf-8").split())


def _signed(value):
    return f"{value:.2f}".replace("-", "−")


def _e3b_auc():
    rows = _rows("e3b_fnn.csv")
    real = [float(r["reliability"]) for r in rows if float(r["fake_share"]) < 0.5]
    fake = [float(r["reliability"]) for r in rows if float(r["fake_share"]) >= 0.5]
    points = sum((a > b) + (a == b) / 2 for a in real for b in fake)  # a tie is one half
    return points / (len(real) * len(fake))


def _e2_rho(mode, multiplicity):
    return mean(
        float(r["rho"]) for r in _rows("e2_syndication.csv")
        if (r["mode"], r["dedup"], int(r["multiplicity"])) == (mode, "True", multiplicity)
    )


@pytest.mark.parametrize("page", PAGES)
def test_e3b_auc(page):
    assert f"AUC = {_e3b_auc():.2f}" in _text(page)
    assert "AUC = 0.09" not in _text(page)


@pytest.mark.parametrize("page", PAGES)
def test_e2_perturbed_copies(page):
    text = _text(page)
    assert f"{_signed(_e2_rho('perturbed', 10))} (m=10)" in text
    assert f"{_signed(_e2_rho('perturbed', 20))} (m=20)" in text
    exact = [_e2_rho("exact", m) for m in (1, 2, 5, 10, 20)]
    assert f"{min(exact):.2f}–{max(exact):.2f}" in text


@pytest.mark.parametrize("page", PAGES)
def test_e6_mean_rank(page):
    # One real outlet against six: each lost comparison costs one rank and 1/6 of the AUC.
    rank = {int(r["budget"]): 1 + 6 * (1 - float(r["auc"])) for r in _rows("e6_anchoring.csv")}
    text = _text(page).replace("k = ", "k=")
    assert f"mean rank of {rank[2000]:.1f} at k=2,000 and {rank[2500]:.1f} at k=2,500" in text
    assert "rank 2 of 7" not in text


def test_results_json():
    experiments = json.loads((ROOT / "docs/data/results.json").read_text(encoding="utf-8"))["experiments"]
    assert experiments["e3b"]["metrics"]["auc_mostly_fake"] == pytest.approx(_e3b_auc())
    e3 = experiments["e3"]["metrics"]
    assert e3["inversion_flag"] is (e3["auc_dedup_on"] < 0.5)
