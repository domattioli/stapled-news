"""Tests for the dashboard data bundle (build_bundle)."""

import json

from stapled.db import connect
from stapled.export.explore import build_bundle


def test_dedup_counts_each_wire_cluster_as_one_article(tmp_path):
    """Seven articles: a cluster of three copies, a cluster of two, two originals.
    After collapsing, two clusters and two originals are left."""
    db = tmp_path / "stream.db"
    conn = connect(str(db))
    conn.execute("INSERT INTO outlet (id, name) VALUES (1, 'a.com')")
    clusters = [10, 10, 10, 11, 11, None, None]
    for i, cluster in enumerate(clusters):
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, ingest_status, dedup_cluster_id) "
            "VALUES (1, ?, 't', 'ok', ?)", (f"u{i}", cluster),
        )
    conn.commit()
    conn.close()

    bundle = build_bundle(None, str(db), None, str(tmp_path / "out" / "explore.json"))

    assert bundle["dedup"] == {
        "total_articles": 7, "syndicated_articles": 5, "clusters": 2, "effective_after_collapse": 4,
    }
    assert json.loads((tmp_path / "out" / "explore.json").read_text())["dedup"] == bundle["dedup"]
