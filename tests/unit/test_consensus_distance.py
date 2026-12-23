"""Unit tests for consensus distance analysis module."""

import json
import sqlite3
import tracemalloc

import numpy as np
import pytest

from stapled.analyze.consensus_distance import (
    PANEL_LEAN,
    PANEL_LEAN5,
    _lean_bucket_weights,
    aggregate_outlets,
    build_event_vectors,
    compute_distances,
    consensus_lean_axis,
    headline_text,
    lean_breakdown,
    panel_spectrum,
    regional_impact,
    syndication_votes,
    token_impacts,
    validate_planted,
    validate_split_half,
    weekly_series,
)
from stapled.db import connect
from stapled.experiments import e7_consensus
from stapled.experiments.runner import run_experiment
from stapled.ingest.us_headlines import load_us_headlines


def test_distances_orientation(tmp_path):
    """Test that deviant outlets show higher mean distance than agreeing ones."""
    db_path = tmp_path / "test_consensus.db"
    conn = connect(str(db_path))

    # Create 3 outlets: A, B (similar), C (deviant)
    outlets = ["A", "B", "C"]
    outlet_ids = {}
    for name in outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    # Create 1 event with 3 articles
    conn.execute("INSERT INTO event (id) VALUES (?)", (1,))

    # Event 1: A & B have similar titles, C has different title
    titles_by_outlet = {
        "A": "Climate change agreement reached in Paris",
        "B": "Paris climate deal finalized",
        "C": "Unrelated headline about sports",
    }

    article_id = 1
    for outlet_name in outlets:
        outlet_id = outlet_ids[outlet_name]
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (outlet_id, f"url-{article_id}", titles_by_outlet[outlet_name], "body", "2024-01-01", "ok"),
        )
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
            (article_id, 1, "occurred", 0.9),
        )
        article_id += 1

    conn.commit()

    # Compute distances
    data = compute_distances(conn, min_outlets=1)
    article_rows = data["articles"]

    # Find distances by outlet
    distances_by_outlet = {}
    for row in article_rows:
        distances_by_outlet[row["outlet"]] = row["distance"]

    # C (deviant) should have higher distance than A or B
    assert distances_by_outlet["C"] > distances_by_outlet["A"]
    assert distances_by_outlet["C"] > distances_by_outlet["B"]

    conn.close()


def test_consensus_headline_membership(tmp_path):
    """Test that consensus headline is one of the member titles."""
    db_path = tmp_path / "test_consensus_headline.db"
    conn = connect(str(db_path))

    outlets = ["X", "Y", "Z"]
    outlet_ids = {}
    for name in outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    # Event 1
    conn.execute("INSERT INTO event (id) VALUES (?)", (1,))

    titles = [
        "Breaking: Government announces new policy",
        "New policy announcement from government",
        "Different topic headline here",
    ]

    article_id = 1
    for outlet_name, title in zip(outlets, titles):
        outlet_id = outlet_ids[outlet_name]
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (outlet_id, f"url-{article_id}", title, "body", "2024-01-01", "ok"),
        )
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
            (article_id, 1, "occurred", 0.9),
        )
        article_id += 1

    conn.commit()

    # Compute distances
    data = compute_distances(conn, min_outlets=1)
    event_rows = data["events"]

    assert len(event_rows) == 1
    consensus_headline = event_rows[0]["consensus_headline"]

    # Consensus must be one of the member titles
    assert consensus_headline in titles

    conn.close()


def test_aggregate_bootstrap_shape(tmp_path):
    """Test aggregate_outlets returns correct shape and bounds."""
    db_path = tmp_path / "test_aggregate.db"
    conn = connect(str(db_path))

    outlets = ["OutletA", "OutletB"]
    outlet_ids = {}
    for name in outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    # Create 2 events, each with 2 outlets
    for event_id in [1, 2]:
        conn.execute("INSERT INTO event (id) VALUES (?)", (event_id,))

    article_id = 1
    for event_id in [1, 2]:
        for outlet_name in outlets:
            outlet_id = outlet_ids[outlet_name]
            conn.execute(
                "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (outlet_id, f"url-{article_id}", f"Title for event {event_id}", "body", "2024-01-01", "ok"),
            )
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
                (article_id, event_id, "occurred", 0.9),
            )
            article_id += 1

    conn.commit()

    # Compute distances and aggregate
    data = compute_distances(conn, min_outlets=1)
    article_rows = data["articles"]

    metrics = aggregate_outlets(article_rows, seed=42, n_boot=100)

    # Check shape
    assert len(metrics) == 2  # 2 outlets
    for m in metrics:
        assert "outlet" in m
        assert "n_articles" in m
        assert "mean_distance" in m
        assert "ci_low" in m
        assert "ci_high" in m
        assert "deciles" in m

        # CI should bracket mean
        assert m["ci_low"] <= m["mean_distance"] <= m["ci_high"]

        # Deciles should have 11 values
        assert len(m["deciles"]) == 11

        # Deciles should be monotonic increasing
        for i in range(len(m["deciles"]) - 1):
            assert m["deciles"][i] <= m["deciles"][i + 1]

    conn.close()


def test_validate_planted_gate(tmp_path):
    """Test planted validation gate logic."""
    db_path = tmp_path / "test_planted.db"
    conn = connect(str(db_path))

    # Create multiple outlets to ensure noise diversity
    outlets = ["Outlet1", "Outlet2", "Outlet3", "Outlet4"]
    outlet_ids = {}
    for name in outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    # Create 2 events to make noise shuffling more interesting
    for event_id in [1, 2]:
        conn.execute("INSERT INTO event (id) VALUES (?)", (event_id,))

    article_id = 1
    # Distinct topics per event so the noise derangement (event 1 gets event 2's
    # consensus headline) is a genuinely different text, not the same string.
    titles_by_event = {
        1: [
            "Government announces new climate policy",
            "Climate agreement signed by leaders",
            "New climate policy announced by government",
            "Leaders sign sweeping climate agreement",
        ],
        2: [
            "Star quarterback traded after playoff defeat",
            "Quarterback trade follows playoff loss",
            "Team trades star quarterback in shakeup",
            "Playoff defeat triggers quarterback trade",
        ],
    }

    for event_id in [1, 2]:
        for outlet_name, title in zip(outlets, titles_by_event[event_id]):
            outlet_id = outlet_ids[outlet_name]
            conn.execute(
                "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (outlet_id, f"url-{article_id}", title, "body", "2024-01-01", "ok"),
            )
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
                (article_id, event_id, "occurred", 0.9),
            )
            article_id += 1

    conn.commit()

    # Compute distances
    data = compute_distances(conn, min_outlets=1)

    # Validate planted
    validation = validate_planted(data)

    # Check structure
    assert "copier_mean" in validation
    assert "noise_mean" in validation
    assert "gate_pass" in validation
    assert isinstance(validation["copier_mean"], float)
    assert isinstance(validation["noise_mean"], float)
    assert isinstance(validation["gate_pass"], bool)

    # Copier (own consensus headline vs real centroid) must sit strictly closer
    # than noise (a different event's headline). Absolute values depend on event
    # size; the ordering is the invariant.
    assert validation["copier_mean"] < validation["noise_mean"]
    assert validation["copier_mean"] < 0.6

    conn.close()


def test_e7_quick_runs(tmp_path):
    """Test E7 experiment on synthetic DB."""
    db_path = tmp_path / "test_e7.db"
    conn = connect(str(db_path))

    # Create 3 outlets
    outlets = ["OutletX", "OutletY", "OutletZ"]
    outlet_ids = {}
    for name in outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    # Create 2 events, both with all 3 outlets
    for event_id in [1, 2]:
        conn.execute("INSERT INTO event (id) VALUES (?)", (event_id,))

    article_id = 1
    for event_id in [1, 2]:
        for outlet_name in outlets:
            outlet_id = outlet_ids[outlet_name]
            conn.execute(
                "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (outlet_id, f"url-{article_id}", f"Headline {event_id} from {outlet_name}", "body", "2024-01-01", "ok"),
            )
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
                (article_id, event_id, "occurred", 0.9),
            )
            article_id += 1

    conn.commit()
    conn.close()

    # Run experiment with quick=True
    config = {
        "db_path": str(db_path),
        "quick": True,
        "min_outlets": 3,
    }

    out_dir = tmp_path / "e7_output"
    entry = run_experiment("e7", e7_consensus.run, config, seed=42, out_dir=str(out_dir))

    # Check CSV exists
    csv_articles_path = out_dir / "e7_consensus_distance.csv"
    assert csv_articles_path.exists()

    with open(csv_articles_path) as f:
        lines = f.readlines()

    header = lines[0].strip()
    assert "article_id" in header and "outlet" in header and "distance" in header

    # Should have 6 articles (2 events × 3 outlets) + header
    assert len(lines) == 7, f"Expected 7 lines, got {len(lines)}"

    # Parse CSV
    for line in lines[1:]:
        parts = line.strip().split(",")
        assert len(parts) == 4
        article_id = int(parts[0])
        outlet = parts[1]
        event_id = int(parts[2])
        distance = float(parts[3])

        assert outlet in outlets
        assert event_id in [1, 2]
        assert 0 <= distance <= 1

    # Check outlet CSV
    csv_outlets_path = out_dir / "e7_outlet_distance.csv"
    assert csv_outlets_path.exists()

    with open(csv_outlets_path) as f:
        lines = f.readlines()

    header = lines[0].strip()
    assert "outlet" in header and "mean_distance" in header

    # Should have 3 outlets + header
    assert len(lines) == 4

    # Check PNG
    png_path = out_dir / "e7_consensus.png"
    assert png_path.exists()
    assert png_path.stat().st_size > 0

    # Check consensus.json
    json_path = out_dir / "consensus.json"
    assert json_path.exists()

    with open(json_path) as f:
        consensus_data = json.load(f)

    assert "generated_at" in consensus_data
    assert "corpus" in consensus_data
    assert "ranking" in consensus_data
    assert "weekly" in consensus_data
    assert "events" in consensus_data
    assert "validation" in consensus_data

    # Check validation structure
    assert "v1_planted" in consensus_data["validation"]
    assert "v2_split_half" in consensus_data["validation"]
    assert "copier_mean" in consensus_data["validation"]["v1_planted"]
    assert "noise_mean" in consensus_data["validation"]["v1_planted"]
    assert "rho" in consensus_data["validation"]["v2_split_half"]

    # Check manifest
    manifest_path = out_dir / "manifest.json"
    assert manifest_path.exists()

    with open(manifest_path) as f:
        manifest = json.load(f)

    assert len(manifest) == 1
    assert manifest[0]["experiment"] == "e7"

    # Check metrics
    metrics = entry["metrics"]
    assert "n_events" in metrics
    assert "n_articles" in metrics
    assert "n_outlets_ranked" in metrics
    assert "v1_gate" in metrics
    assert "v2_rho" in metrics
    assert "v2_gate" in metrics
    assert "top_outlet" in metrics
    assert "bottom_outlet" in metrics

    # Validate metric ranges
    assert metrics["n_events"] >= 1
    assert metrics["n_articles"] >= 1
    assert metrics["n_outlets_ranked"] >= 1


def test_build_event_vectors(tmp_path):
    """Test TF-IDF vectorizer creation."""
    titles = [
        "Breaking news about climate change",
        "Climate deal announced",
        "Sports news headline",
    ]

    vectorizer_dict, vectors = build_event_vectors(titles)

    # Check dimensions
    assert vectors.shape[0] == 3  # 3 titles
    assert vectors.shape[1] > 0  # Some features

    # Check L2 norm is 1 for each row (normalized)
    import numpy as np
    for i in range(vectors.shape[0]):
        row_norm = np.linalg.norm(vectors[i].toarray())
        assert abs(row_norm - 1.0) < 1e-5, f"Row {i} not L2 normalized"

    # Check vectorizer_dict
    assert "word" in vectorizer_dict
    assert "char" in vectorizer_dict


def test_lean_bucket_weights_equalizes_bucket_totals():
    """Each present PANEL_LEAN bucket should receive equal total weight,
    regardless of how many outlets/articles are in it."""
    # 6 left-rated outlets, 1 right-rated, 1 unrated.
    outlets = [
        "nytimes.com", "cnn.com", "washingtonpost.com",
        "npr.org", "msnbc.com", "vox.com",
        "foxnews.com",
        "some-unrated-blog.example",
    ]
    w = _lean_bucket_weights(outlets)
    totals = {}
    from stapled.analyze.consensus_distance import PANEL_LEAN
    for outlet, weight in zip(outlets, w):
        bucket = PANEL_LEAN.get(outlet, "unrated")
        totals[bucket] = totals.get(bucket, 0.0) + weight

    assert len(totals) == 3  # left, right, unrated all present
    shares = list(totals.values())
    assert all(abs(s - shares[0]) < 1e-9 for s in shares), (
        f"bucket totals should be equal, got {totals}"
    )
    assert abs(sum(shares) - 1.0) < 1e-9


def test_lean_bucket_weights_single_bucket_is_uniform():
    """With no PANEL_LEAN outlets present, balancing degenerates to uniform
    per-article weight (preserves pre-existing behavior for unrated-only
    events, and for tests using synthetic outlet names)."""
    outlets = ["A", "B", "C"]
    w = _lean_bucket_weights(outlets)
    assert np.allclose(w, [1.0 / 3, 1.0 / 3, 1.0 / 3])


def _add_story(conn, event_id, articles):
    """Insert one event; articles is a list of (outlet name, title)."""
    conn.execute("INSERT INTO event (id) VALUES (?)", (event_id,))
    for i, (outlet, title) in enumerate(articles):
        conn.execute("INSERT OR IGNORE INTO outlet (name) VALUES (?)", (outlet,))
        cur = conn.execute(
            "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
            "VALUES ((SELECT id FROM outlet WHERE name = ?), ?, ?, 'b', '2024-01-01', 'ok')",
            (outlet, f"url-{event_id}-{i}", title),
        )
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, 'x', 0.9)",
            (cur.lastrowid, event_id),
        )
    conn.commit()


def _bucket_totals(outlets, weights):
    totals = {}
    for outlet, w in zip(outlets, weights):
        bucket = PANEL_LEAN.get(outlet, "unrated")
        totals[bucket] = totals.get(bucket, 0.0) + w
    return totals


def test_lean_bucket_weights_hand_computed_wire_heavy_camp():
    """Left camp: three copies of one wire headline (1/3 vote each) plus one
    original (1 vote), so 2 votes share the left half. Right camp: 1 vote.

        left copies  1/2 * (1/3) / 2 = 1/12 each, left original 1/2 * 1/2 = 1/4
        right        1/2
    """
    titles = ["Wire copy", "wire  copy", "Wire copy", "Own words", "Other camp"]
    outlets = ["nytimes.com", "cnn.com", "npr.org", "msnbc.com", "foxnews.com"]
    votes = syndication_votes(titles)
    assert np.allclose(votes, [1 / 3, 1 / 3, 1 / 3, 1, 1])
    w = _lean_bucket_weights(outlets, votes)
    assert np.allclose(w, [1 / 12, 1 / 12, 1 / 12, 1 / 4, 1 / 2])


def test_lean_bucket_totals_equal_for_any_wire_density():
    """Whatever share of each camp is wire copy, and whichever camps are absent,
    the camps that are present weigh the same and the weights sum to 1."""
    pool = ["nytimes.com", "npr.org", "reuters.com", "apnews.com", "foxnews.com",
            "breitbart.com", "local-a.example", "local-b.example"]
    rng = np.random.default_rng(7)
    for _ in range(200):
        n = int(rng.integers(1, 30))
        outlets = [str(o) for o in rng.choice(pool, size=n)]
        # Few distinct titles means heavy syndication, within and across camps.
        titles = [f"headline {rng.integers(0, max(1, n // int(rng.integers(1, 6))))}" for _ in outlets]
        w = _lean_bucket_weights(outlets, syndication_votes(titles))
        totals = _bucket_totals(outlets, w)
        assert np.allclose(list(totals.values()), 1.0 / len(totals)), (outlets, titles, totals)


def test_lean_bucket_with_no_votes_takes_no_share():
    """A camp whose articles all carry zero weight drops out instead of
    dividing by zero, and the rest still split the whole."""
    w = _lean_bucket_weights(["nytimes.com", "foxnews.com", "apnews.com"], np.array([1.0, 0.0, 1.0]))
    assert np.allclose(w, [0.5, 0.0, 0.5])


def test_wire_heavy_camp_keeps_its_half_of_the_centroid(tmp_path):
    """Two camps with one distinct headline each are symmetric: the centroid is
    halfway between the two wordings, so both sit at the same distance no matter
    how many outlets in one camp ran the wire copy."""
    for copies in (1, 2, 8):
        conn = connect(str(tmp_path / f"wire{copies}.db"))
        left = [o for o, lean in PANEL_LEAN.items() if lean == "left"][:copies]
        _add_story(conn, 1, [(o, "Senate passes the infrastructure funding bill") for o in left]
                   + [("foxnews.com", "Lawmakers clash over pork-laden spending package")])
        distance = {r["outlet"]: r["distance"] for r in compute_distances(conn, min_outlets=1)["articles"]}
        assert distance["foxnews.com"] == pytest.approx(distance[left[0]], abs=1e-9), copies
        conn.close()


def test_wire_copies_do_not_manufacture_consensus(tmp_path):
    """Five verbatim copies are one vote, so three outlets that agree in their own
    words are the consensus and the wire headline is the one that sits far away."""
    conn = connect(str(tmp_path / "wire.db"))
    _add_story(conn, 1, [(f"station{i}.com", "Zoning board weighs downtown parking rules") for i in range(5)] + [
        ("a.com", "Senate approves sweeping climate package"),
        ("b.com", "Senate approves sweeping climate package tonight"),
        ("c.com", "Senate approves climate package"),
    ])
    data = compute_distances(conn, min_outlets=1)
    conn.close()
    assert data["events"][0]["consensus_headline"].startswith("Senate approves")
    distance = {r["outlet"]: r["distance"] for r in data["articles"]}
    assert max(distance[o] for o in ("a.com", "b.com", "c.com")) < distance["station0.com"]


def test_compute_distances_lean_balanced_controls_for_panel_skew(tmp_path):
    """A story covered by 6 left-rated outlets running two wire headlines and 1
    right-rated outlet writing distinctly different wording: with syndication
    dedup alone the left camp still casts two votes to one. Under lean-balanced
    weighting, left and right each get equal say in the centroid, which must
    pull the centroid toward the right outlet's wording — shrinking its
    distance relative to the unbalanced case."""
    db_path = tmp_path / "test_lean_balance.db"
    conn = connect(str(db_path))

    left_outlets = [
        "nytimes.com", "cnn.com", "washingtonpost.com",
        "npr.org", "msnbc.com", "vox.com",
    ]
    right_outlets = ["foxnews.com"]
    all_outlets = left_outlets + right_outlets

    outlet_ids = {}
    for name in all_outlets:
        cursor = conn.execute("INSERT INTO outlet (name) VALUES (?)", (name,))
        outlet_ids[name] = cursor.lastrowid

    conn.execute("INSERT INTO event (id) VALUES (?)", (1,))

    article_id = 1
    for i, name in enumerate(left_outlets):
        left_title = ("Senate passes the infrastructure funding bill" if i < 3
                      else "Senate approves the infrastructure spending package")
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (outlet_ids[name], f"url-{article_id}",
             left_title, "body", "2024-01-01", "ok"),
        )
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
            (article_id, 1, "occurred", 0.9),
        )
        article_id += 1
    for name in right_outlets:
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, body, published_at, ingest_status) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (outlet_ids[name], f"url-{article_id}",
             "Lawmakers clash over pork-laden spending package", "body", "2024-01-01", "ok"),
        )
        conn.execute(
            "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, ?, ?)",
            (article_id, 1, "occurred", 0.9),
        )
        article_id += 1
    conn.commit()

    unbalanced = compute_distances(conn, min_outlets=1, lean_balanced=False)
    balanced = compute_distances(conn, min_outlets=1, lean_balanced=True)

    def right_distance(data):
        return next(r["distance"] for r in data["articles"] if r["outlet"] == "foxnews.com")

    def mean_left_distance(data):
        left_rows = [r["distance"] for r in data["articles"] if r["outlet"] in left_outlets]
        return sum(left_rows) / len(left_rows)

    assert right_distance(balanced) < right_distance(unbalanced), (
        "balancing should pull the centroid toward the outnumbered bucket, "
        "shrinking its distance from consensus"
    )
    assert mean_left_distance(balanced) > mean_left_distance(unbalanced), (
        "balancing should move the centroid away from the numerically-dominant "
        "bucket's exact wording, growing its distance from consensus"
    )

    conn.close()


def test_weekly_series_handles_more_articles_than_sqlite_variables(tmp_path):
    """The analyzed corpus outgrows SQLite's bound-variable cap, so the date
    lookup must not bind one variable per article. first_seen, when present,
    still wins over published_at on both sides of a chunk boundary."""
    conn = connect(str(tmp_path / "weekly.db"))
    conn.execute("INSERT INTO outlet (id, name) VALUES (1, 'a.example')")
    n = 2000
    conn.executemany(
        "INSERT INTO article (id, outlet_id, url, title, body, published_at, ingest_status) "
        "VALUES (?, 1, ?, 't', 'b', '2024-01-03', 'ok')",
        [(i, f"u{i}") for i in range(1, n + 1)],
    )
    conn.executemany(
        "INSERT INTO fp_article_meta (url, outlet, section, first_seen, last_seen) "
        "VALUES (?, 'a.example', 's', '2024-01-10T00:00:00', '2024-01-10T00:00:00')",
        [(f"u{i}",) for i in range(1, n + 1, 2)],
    )
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 999)
    rows = [
        {"article_id": i, "outlet": "a.example", "event_id": 1, "distance": 0.25 if i % 2 else 0.75}
        for i in range(1, n + 1)
    ]

    series = weekly_series(conn, rows)

    assert series == {
        "a.example": [
            {"week": "2024-W01", "mean_distance": 0.75, "n_articles": n // 2},
            {"week": "2024-W02", "mean_distance": 0.25, "n_articles": n // 2},
        ]
    }
    conn.close()


def _split_half_rows(outlet_means, n_events=40, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    return [
        {"article_id": i, "outlet": o, "event_id": e, "distance": m + noise * rng.normal()}
        for i, (e, (o, m)) in enumerate(
            (e, om) for e in range(n_events) for om in outlet_means.items()
        )
    ]


def test_split_half_separates_stable_from_random_rankings():
    """Outlets with a real, stable order pass the gate; outlets that differ only
    by noise do not pass more often than chance allows."""
    stable = {f"o{i}": 0.1 + 0.05 * i for i in range(12)}
    result = validate_split_half(_split_half_rows(stable, noise=0.02), seed=1)
    assert result["n_outlets"] == 12
    assert result["rho"] > 0.9
    assert result["gate_pass"] is True

    flat = {f"o{i}": 0.5 for i in range(12)}
    results = [
        validate_split_half(_split_half_rows(flat, noise=0.05, seed=s), seed=s) for s in range(40)
    ]
    assert abs(np.mean([r["rho"] for r in results])) < 0.2
    assert np.mean([r["gate_pass"] for r in results]) < 0.15


def test_split_half_does_not_pass_on_a_handful_of_outlets():
    """Two outlets always correlate at +1 or -1, so agreement between two halves
    says nothing until enough outlets are ranked."""
    flat = {"o0": 0.5, "o1": 0.5}
    results = [
        validate_split_half(_split_half_rows(flat, noise=0.05, seed=s), seed=s) for s in range(20)
    ]
    assert {abs(round(r["rho"], 6)) for r in results} == {1.0}
    assert not any(r["gate_pass"] for r in results)

    for n, passes in ((8, False), (9, True)):
        stable = {f"o{i}": 0.1 + 0.05 * i for i in range(n)}
        result = validate_split_half(_split_half_rows(stable), seed=1)
        assert result == {"rho": pytest.approx(1.0), "n_outlets": n, "gate_pass": passes}


def test_split_half_counts_only_outlets_with_ten_headlines_in_both_halves():
    """20 stories make two halves of 10. An outlet that missed one story has 9
    headlines in one half and is left out."""
    rows = _split_half_rows({f"o{i}": 0.1 + 0.05 * i for i in range(10)}, n_events=20)
    rows = [r for r in rows if not (r["outlet"] == "o0" and r["event_id"] == 7)]
    assert validate_split_half(rows, seed=1)["n_outlets"] == 9


def test_widely_covered_stories_count_for_more_in_an_outlets_average():
    """Weights are the outlet count of each story: (9 * 0.2 + 1 * 0.8) / 10 = 0.26.
    The same weights apply to the mean of each camp."""
    rows = [
        {"article_id": 1, "event_id": 1, "outlet": "cnn.com", "distance": 0.2, "event_outlets": 9},
        {"article_id": 2, "event_id": 2, "outlet": "cnn.com", "distance": 0.8, "event_outlets": 1},
    ]
    assert aggregate_outlets(rows, n_boot=10)[0]["mean_distance"] == pytest.approx(0.26)
    assert lean_breakdown(rows, n_boot=10)["groups"]["left"]["mean_distance"] == pytest.approx(0.26)


def test_panel_spectrum_places_the_panel_on_the_side_that_has_the_coverage():
    """-2 is left and +2 is right: three votes for a left outlet and one for a
    right outlet average to (3 * -2 + 1 * 2) / 4 = -1."""
    rows = [{"outlet": "huffpost.com", "event_outlets": 3}, {"outlet": "breitbart.com", "event_outlets": 1}]
    assert [PANEL_LEAN5[r["outlet"]] for r in rows] == ["left", "right"]
    spectrum = panel_spectrum(rows)
    assert spectrum["mean_ordinal"] == -1.0
    assert spectrum["by_category"]["left"]["weighted_share"] == 0.75


def test_regional_impact_counts_stories_where_most_outlets_are_unrated():
    stories = {
        1: ["cnn.com", "wtnh.com", "kvoa.com"],  # 2 of 3 unrated: majority
        2: ["cnn.com", "foxnews.com", "wtnh.com"],  # 1 of 3
        3: ["cnn.com", "wtnh.com"],  # exactly half is not a majority
        4: ["cnn.com", "foxnews.com"],
    }
    rows = [
        {"event_id": e, "outlet": o, "distance": 0.4 if o in PANEL_LEAN5 else 0.7}
        for e, outlets in stories.items() for o in outlets
    ]
    impact = regional_impact(rows)
    assert (impact["events_total"], impact["events_unrated_majority"]) == (4, 1)
    assert (impact["mean_drift_rated"], impact["mean_drift_unrated"]) == (0.4, 0.7)
    assert (impact["n_unrated"], impact["n_total"], impact["n_unrated_outlets"]) == (4, 10, 2)


def test_planted_gate_separates_a_copier_from_an_unrelated_headline():
    """Hand-checkable centroid: when every member prints the same headline, the
    copier sits at distance 0 and a headline without shared words at 1."""
    titles = {1: "Senate approves climate package", 2: "Zoo hosts jumbo picnic"}
    data = {
        "articles": [{"event_id": e, "title": t, "distance": 0.5} for e, t in titles.items() for _ in range(3)],
        "events": [{"event_id": e, "consensus_headline": t} for e, t in titles.items()],
    }
    result = validate_planted(data)
    assert result["copier_mean"] == pytest.approx(0.0, abs=1e-9)
    assert result["noise_mean"] == pytest.approx(1.0, abs=1e-9)
    assert result["gate_pass"] is True


def test_planted_gate_memory_does_not_grow_with_the_vocabulary():
    """One story can hold most of the corpus. Its headlines were expanded to a
    dense headline-by-vocabulary matrix: 3.4 GB on the published corpus."""
    rng = np.random.default_rng(0)
    words = ["".join(w) for w in rng.choice(list("abcdefghijklmnopqrstuvwxyz"), size=(3000, 6))]
    titles = [" ".join(rng.choice(words, 6)) for _ in range(3000)]
    data = {
        "articles": [{"event_id": 1 if i < 2990 else 2, "title": t, "distance": 0.8} for i, t in enumerate(titles)],
        "events": [{"event_id": 1, "consensus_headline": titles[0]}, {"event_id": 2, "consensus_headline": titles[-1]}],
    }
    tracemalloc.start()
    try:
        validate_planted(data)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 60e6, f"peak {peak / 1e6:.0f} MB; a dense matrix needs about {2990 * 8000 * 8 / 1e6:.0f} MB"


LEFT_WORDS = "Senate approves sweeping climate spending package"
RIGHT_WORDS = "Lawmakers ram through costly green energy handout"


def test_lean_axis_scores_the_same_consensus_as_the_distances(tmp_path):
    """The direction axis and the distance ranking describe one consensus, so
    they must name the same consensus headline. Five verbatim wire copies are
    one vote: the two originals that agree with each other carry the left camp."""
    conn = connect(str(tmp_path / "axis.db"))
    wire = "Zoning board weighs downtown parking rules tonight"
    _add_story(conn, 1, [(o, wire) for o in ("nytimes.com", "cnn.com", "npr.org", "vox.com", "salon.com")]
               + [("msnbc.com", LEFT_WORDS), ("huffpost.com", LEFT_WORDS + " today"),
                  ("foxnews.com", RIGHT_WORDS), ("breitbart.com", "Taxpayers stuck with huge bill"),
                  ("dailywire.com", "Critics slam reckless vote")])

    event = compute_distances(conn, min_outlets=1)["events"][0]
    axis = consensus_lean_axis(conn, min_outlets=1, n_boot=10)["per_event"][0]

    assert event["consensus_headline"] != wire
    assert axis["consensus_headline"] == event["consensus_headline"]
    assert (axis["n_left"], axis["n_right"]) == (7, 3)
    conn.close()


def test_camp_wording_does_not_depend_on_what_other_camps_run(tmp_path):
    """Two right-rated outlets, two headlines: each is half of the right camp's
    wording, also when one of them is a wire headline that four left outlets ran."""
    conn = connect(str(tmp_path / "camps.db"))
    wire = "Zoning board weighs downtown parking rules tonight"
    _add_story(conn, 1, [(o, wire) for o in ("nytimes.com", "cnn.com", "npr.org", "vox.com")]
               + [("foxnews.com", wire), ("breitbart.com", RIGHT_WORDS)])

    axis = consensus_lean_axis(conn, min_outlets=1, n_boot=10)["per_event"][0]

    _, vectors = build_event_vectors([wire] * 5 + [RIGHT_WORDS])
    left, right_own = vectors[0].toarray().ravel(), vectors[5].toarray().ravel()
    right = (left + right_own) / np.linalg.norm(left + right_own)
    assert axis["separation"] == pytest.approx(np.linalg.norm(right - left), abs=1e-4)
    conn.close()


def test_lean_axis_orientation_and_mirror(tmp_path):
    """0 is the left camp's wording and 1 the right camp's: with a center outlet
    copying the left wording the consensus sits left of 0.5, and swapping which
    camp wrote which headline mirrors the position."""
    positions = []
    for i, (left, right) in enumerate([(LEFT_WORDS, RIGHT_WORDS), (RIGHT_WORDS, LEFT_WORDS)]):
        conn = connect(str(tmp_path / f"mirror{i}.db"))
        _add_story(conn, 1, [("cnn.com", left), ("foxnews.com", right), ("apnews.com", LEFT_WORDS + " today")])
        positions.append(consensus_lean_axis(conn, min_outlets=1, n_boot=10)["mean_position"])
        conn.close()
    assert 0.0 < positions[0] < 0.45
    assert positions[1] == pytest.approx(1.0 - positions[0], abs=1e-3)


def test_escaped_and_plain_copies_of_a_headline_are_the_same_headline(tmp_path):
    """Feeds that HTML-escape their titles carry the same words as feeds that do
    not: one wire vote, zero distance between them, no entity digits as words."""
    conn = connect(str(tmp_path / "entities.db"))
    _add_story(conn, 1, [
        ("nytimes.com", "Trump’s <i>Time</i> cover isn’t real"),
        ("breitbart.com", "Trump&#8217;s &lt;i&gt;Time&lt;/i&gt; cover isn&#8217;t real"),
        ("apnews.com", "Magazine cover on club wall is fake"),
    ])
    data = compute_distances(conn, min_outlets=1)
    rows = {r["outlet"]: r for r in data["articles"]}
    assert rows["breitbart.com"]["title"] == "Trump’s Time cover isn’t real"
    assert rows["breitbart.com"]["distance"] == pytest.approx(rows["nytimes.com"]["distance"])

    words = {t["token"] for headline in token_impacts([r["title"] for r in data["articles"]]) for t in headline}
    assert not words & {"8217", "lt", "gt", "i"}

    # The only left and the only right headline are the same sentence, so there
    # is no left-right wording axis to place this story on.
    assert consensus_lean_axis(conn, min_outlets=1)["n_events_scored"] == 0
    conn.close()


def test_headline_text_keeps_literal_angle_brackets():
    assert headline_text("Odds: 3 < 5 &amp; rising") == "Odds: 3 < 5 & rising"
    assert headline_text(None) == ""


def test_explorer_word_colours_explain_the_printed_distance(tmp_path):
    """Each explorer row prints a distance and colours the words behind it. Both
    must come from the same centroid, so the word attributions add up to the
    printed distance, also when only a few of the event's headlines are shown
    and the panel is skewed and wire-heavy."""
    conn = connect(str(tmp_path / "explorer.db"))
    wire = "Senate passes infrastructure funding bill"
    _add_story(conn, 1, [(f"station{i}.example", wire) for i in range(9)] + [
        ("station9.example", "Senate passes roads and bridges funding bill"),
        ("nytimes.com", "Senate approves sweeping infrastructure package"),
        ("cnn.com", "Senate approves sweeping infrastructure package after debate"),
        ("npr.org", "What the infrastructure package means for commuters"),
        ("apnews.com", "Infrastructure bill clears Senate"),
        ("foxnews.com", "Lawmakers ram through costly spending bill"),
        ("nationalreview.com", "Costly spending bill rewards special interests"),
    ])
    data = compute_distances(conn, min_outlets=1)
    printed = {(r["outlet"], r["event_id"]): r["distance"] for r in data["articles"]}

    detail = e7_consensus._build_events_detail(data["articles"], data["events"])

    assert len(detail) == 1
    members = detail[0]["members"]
    assert len({m["lean5"] for m in members}) == len(members) == 5
    exact = 0
    for m in members:
        explained = 1.0 - sum(t["weight"] * t["alignment"] for t in m["tokens"])
        assert m["distance"] == pytest.approx(printed[m["outlet"], 1], abs=1e-4)
        # Alignment is capped at 1 for display; a capped word can only make the
        # explained distance come out larger, never smaller.
        assert explained > m["distance"] - 2e-3, m["outlet"]
        if all(t["alignment"] < 1.0 for t in m["tokens"]):
            exact += 1
            assert explained == pytest.approx(m["distance"], abs=2e-3), m["outlet"]
    assert exact >= 3
    conn.close()


def test_e7_bundle_names_the_corpus_it_was_built_from(tmp_path):
    """The bundle's provenance follows the loader that filled the database, not a
    fixed string: US headlines must not be credited to the German archive."""
    csv_path = tmp_path / "headlines.csv"
    stories = ["Senate passes infrastructure funding bill", "Court upholds state voting law"]
    csv_path.write_text("domain,title,url,seendate,source\n" + "".join(
        f"{o}.com,{t} says {o},https://{o}.com/{i},2026-06-1{i}T00:00:00Z,rss\n"
        for i, t in enumerate(stories) for o in ("nytimes", "foxnews", "apnews")
    ))
    db_path = tmp_path / "us.db"
    conn = connect(str(db_path))
    load_us_headlines(conn, path=str(csv_path), min_outlet_articles=1)
    for i, title in enumerate(stories, start=1):
        conn.execute("INSERT INTO event (id) VALUES (?)", (i,))
        conn.execute(
            "UPDATE claim SET event_id = ? WHERE article_id IN (SELECT id FROM article WHERE title LIKE ?)",
            (i, title + "%"),
        )
    conn.commit()
    conn.close()

    e7_consensus.run({"db_path": str(db_path), "quick": True}, seed=1, out_dir=str(tmp_path / "out"))

    corpus = json.loads((tmp_path / "out" / "consensus.json").read_text())["corpus"]
    assert corpus["repo"].startswith("domattioli/stapled-news")
    assert (corpus["n_events"], corpus["n_articles"]) == (2, 6)
    assert (corpus["since"], corpus["until"]) == ("2026-06-10", "2026-06-11")


def test_e7_reads_commits_that_are_still_in_the_write_ahead_log(tmp_path):
    """A loader that still holds its connection open has not checkpointed yet."""
    db_path = tmp_path / "open.db"
    conn = connect(str(db_path))
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    _add_story(conn, 1, [("nytimes.com", LEFT_WORDS), ("apnews.com", LEFT_WORDS + " today"), ("foxnews.com", RIGHT_WORDS)])
    _add_story(conn, 2, [("nytimes.com", "Court upholds voting law"), ("apnews.com", "Voting law upheld"), ("foxnews.com", "Court backs law")])
    assert (tmp_path / "open.db-wal").stat().st_size > 0

    result = e7_consensus.run({"db_path": str(db_path), "quick": True}, seed=1, out_dir=str(tmp_path / "out"))
    conn.close()

    assert (result["metrics"]["n_events"], result["metrics"]["n_articles"]) == (2, 6)


def test_e7_reports_a_missing_database_and_does_not_create_it(tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError):
        e7_consensus.run({"db_path": str(missing)}, seed=1, out_dir=str(tmp_path / "out"))
    assert not missing.exists()
