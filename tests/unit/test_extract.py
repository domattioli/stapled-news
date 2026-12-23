"""Tests for claim extraction."""

import sqlite3
import tempfile
from pathlib import Path

from stapled.db import connect, insert_and_get_id
from stapled.extract.claims import extract_all_unextracted, extract_claims_from_article
from stapled.extract.framing import update_all_framing, update_framing_for_article
from stapled.synth.generator import generate


def test_extract_claims_basic():
    """Test basic claim extraction."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        outlet_id = insert_and_get_id(
            conn,
            "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)",
            ("test", 0),
        )

        article_id = insert_and_get_id(
            conn,
            """INSERT INTO article
               (outlet_id, url, title, body, ingest_status)
               VALUES (?, ?, ?, ?, 'ok')""",
            (
                outlet_id,
                "url1",
                "Congress Passes Bill",
                "Congress passed a new bill on healthcare. The bill was approved by 220 to 215.",
            ),
        )

        counts = extract_claims_from_article(
            conn,
            article_id,
            "Congress Passes Bill",
            "Congress passed a new bill on healthcare. The bill was approved by 220 to 215.",
        )

        assert counts["claims_created"] > 0

        # Check claims exist
        cursor = conn.execute("SELECT COUNT(*) FROM claim WHERE article_id = ?", (article_id,))
        claim_count = cursor.fetchone()[0]
        assert claim_count > 0


def test_extract_claims_with_framing():
    """Test that framing metadata is extracted."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        outlet_id = insert_and_get_id(
            conn,
            "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)",
            ("test", 0),
        )

        article_id = insert_and_get_id(
            conn,
            """INSERT INTO article
               (outlet_id, url, title, body, ingest_status)
               VALUES (?, ?, ?, ?, 'ok')""",
            (
                outlet_id,
                "url1",
                "Official Denies Report",
                "Officials denied that the program was expanded. The spokesman issued a statement refuting the allegations.",
            ),
        )

        extract_claims_from_article(
            conn,
            article_id,
            "Official Denies Report",
            "Officials denied that the program was expanded. The spokesman issued a statement refuting the allegations.",
        )

        update_framing_for_article(
            conn,
            article_id,
            "Officials denied that the program was expanded. The spokesman issued a statement refuting the allegations.",
        )

        # Check that claims have framing metadata
        cursor = conn.execute(
            "SELECT attribution, hedging FROM claim WHERE article_id = ?",
            (article_id,),
        )
        rows = cursor.fetchall()
        assert len(rows) > 0
        # Should have some claims with attribution
        attributions = [row[0] for row in rows]
        assert any(attr in ["official", "direct"] for attr in attributions)


def _add_articles(conn, bodies):
    """One real outlet, one article per body. Returns article ids."""
    outlet_id = insert_and_get_id(conn, "INSERT INTO outlet (name) VALUES (?)", ("batch-outlet",))
    ids = [
        insert_and_get_id(
            conn,
            "INSERT INTO article (outlet_id, url, title, body) VALUES (?, ?, 'Story', ?)",
            (outlet_id, f"url{i}", body),
        )
        for i, body in enumerate(bodies)
    ]
    conn.commit()
    return ids


def _articles_with_claims(conn):
    return {row[0] for row in conn.execute("SELECT DISTINCT article_id FROM claim")}


def test_extract_all_unextracted_can_be_limited_to_a_batch(tmp_path):
    conn = connect(str(tmp_path / "test.db"))
    old, new = _add_articles(conn, ["Congress passed a new budget."] * 2)

    assert extract_all_unextracted(conn, [])["articles_processed"] == 0
    # More ids than SQLite allows bound parameters.
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
    assert extract_all_unextracted(conn, [new, *range(1000, 1030)]) == {
        "articles_processed": 1,
        "claims_created": 1,
    }
    assert _articles_with_claims(conn) == {new}

    extract_all_unextracted(conn)
    assert _articles_with_claims(conn) == {old, new}


def test_framing_runs_once_per_claim(tmp_path):
    """Unhedged and strongly hedged claims must not match the 'unframed' filter again."""
    conn = connect(str(tmp_path / "test.db"))
    _add_articles(
        conn,
        [
            "Congress passed a new budget.",
            "Congress passed a budget that could fail.",
            "Congress passed a budget that allegedly helps.",
        ],
    )
    # As a loader writes it: certainty set, framing columns left alone.
    loaded = _add_loader_claim(conn)
    extract_all_unextracted(conn)

    assert update_all_framing(conn) == {"claims_updated": 4}
    framed = conn.execute("SELECT hedging, certainty FROM claim ORDER BY id").fetchall()
    assert [tuple(row) for row in framed] == [
        ("weak", 0.75),
        ("none", 1.0),
        ("strong", 0.5),
        ("weak", 0.75),
    ]
    assert loaded == 1
    assert update_all_framing(conn) == {"claims_updated": 0}


def _add_loader_claim(conn):
    article_id = insert_and_get_id(
        conn,
        "INSERT INTO article (outlet_id, url, title, body) VALUES (1, 'loader', 'Senator reportedly quits', '')",
        (),
    )
    return insert_and_get_id(
        conn,
        "INSERT INTO claim (article_id, actor, action, object, certainty, extraction_score) "
        "VALUES (?, 'Senator', 'occurred', 'reportedly quits', 0.7, 0.5)",
        (article_id,),
    )


def test_framing_can_be_limited_to_a_batch(tmp_path):
    conn = connect(str(tmp_path / "test.db"))
    old, new = _add_articles(conn, ["Congress passed a budget that could fail."] * 2)
    extract_all_unextracted(conn)

    assert update_all_framing(conn, []) == {"claims_updated": 0}
    # More ids than SQLite allows bound parameters.
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
    assert update_all_framing(conn, [new, *range(1000, 1030)]) == {"claims_updated": 1}
    hedging = dict(conn.execute("SELECT article_id, hedging FROM claim").fetchall())
    assert hedging == {old: "none", new: "strong"}


def test_framing_leaves_synthetic_claims_alone(tmp_path):
    """Synthetic certainty and valence are seeded; overwriting them corrupts the corpus."""
    conn = connect(str(tmp_path / "test.db"))
    generate(
        conn,
        {"outlets": [{"name": "s", "reliability": 0.7, "bias": 0.1, "calibration": 1.0}], "n_events": 5},
        seed=3,
    )
    query = "SELECT certainty, valence, hedging, attribution FROM claim ORDER BY id"
    before = [tuple(row) for row in conn.execute(query)]

    assert update_all_framing(conn) == {"claims_updated": 0}
    assert [tuple(row) for row in conn.execute(query)] == before
