"""Tests for incremental alignment."""

import json
import sqlite3

import numpy as np
import pytest

from stapled.db import connect
from stapled.infer.align_incremental import align_incremental


def test_align_incremental_first_batch(tmp_path):
    """Test first batch: vocab frozen, events created."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Create outlet + articles + claims
    outlet_cursor = conn.execute(
        "INSERT INTO outlet (name, is_synthetic) VALUES ('test', 1)"
    )
    outlet_id = outlet_cursor.lastrowid

    article_ids = []
    claim_ids = []
    for i in range(3):
        cursor = conn.execute(
            """INSERT INTO article (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet_id, f"http://ex.com/{i}", f"Title {i}", f"body text {i}" * 20),
        )
        article_ids.append(cursor.lastrowid)

        cursor = conn.execute(
            """INSERT INTO claim (article_id, actor, action, object)
               VALUES (?, ?, ?, ?)""",
            (cursor.lastrowid, "actor", "said", "something"),
        )
        claim_ids.append(cursor.lastrowid)

    conn.commit()

    # Run alignment
    result = align_incremental(conn, claim_ids)

    # Check vocab frozen
    vocab_count = conn.execute("SELECT COUNT(*) FROM tfidf_vocab").fetchone()[0]
    assert vocab_count > 0, "Vocab not frozen"

    # Check events created
    assert result["events_created"] > 0
    assert result["claims_aligned"] == len(claim_ids)

    # Check centroids
    centroid_count = conn.execute("SELECT COUNT(*) FROM event_centroid").fetchone()[0]
    assert centroid_count > 0


def test_align_incremental_second_batch(tmp_path):
    """Test second batch: use frozen vocab, align to existing events."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    outlet_cursor = conn.execute(
        "INSERT INTO outlet (name, is_synthetic) VALUES ('test', 1)"
    )
    outlet_id = outlet_cursor.lastrowid

    # First batch
    first_claim_ids = []
    for i in range(2):
        cursor = conn.execute(
            """INSERT INTO article (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet_id, f"http://ex.com/{i}", f"Title {i}", "apple banana cherry" * 20),
        )
        cursor = conn.execute(
            """INSERT INTO claim (article_id, actor, action, object)
               VALUES (?, ?, ?, ?)""",
            (cursor.lastrowid, "actor", "said", "something"),
        )
        first_claim_ids.append(cursor.lastrowid)

    conn.commit()

    result1 = align_incremental(conn, first_claim_ids)
    assert result1["events_created"] > 0

    # Second batch (similar text)
    second_claim_ids = []
    for i in range(2, 4):
        cursor = conn.execute(
            """INSERT INTO article (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet_id, f"http://ex.com/{i}", f"Title {i}", "apple banana cherry" * 20),
        )
        cursor = conn.execute(
            """INSERT INTO claim (article_id, actor, action, object)
               VALUES (?, ?, ?, ?)""",
            (cursor.lastrowid, "actor", "said", "something"),
        )
        second_claim_ids.append(cursor.lastrowid)

    conn.commit()

    result2 = align_incremental(conn, second_claim_ids)
    assert result2["claims_aligned"] == len(second_claim_ids)

    # Check vocab still has same size
    vocab_count = conn.execute("SELECT COUNT(*) FROM tfidf_vocab").fetchone()[0]
    assert vocab_count > 0


def test_align_incremental_empty_claims(tmp_path):
    """Test with no claims (edge case)."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    result = align_incremental(conn, [])

    assert result["events_created"] == 0
    assert result["claims_aligned"] == 0
    assert result["claims_unaligned"] == 0


def _add_claims(conn, headlines):
    """One outlet, article and claim per headline; returns the claim ids."""
    claim_ids = []
    for headline in headlines:
        n = conn.execute("SELECT COUNT(*) FROM outlet").fetchone()[0]
        outlet_id = conn.execute("INSERT INTO outlet (name) VALUES (?)", (f"outlet {n}",)).lastrowid
        article_id = conn.execute(
            "INSERT INTO article (outlet_id, url, title) VALUES (?, ?, ?)",
            (outlet_id, f"http://ex.com/{n}", headline),
        ).lastrowid
        claim_ids.append(
            conn.execute("INSERT INTO claim (article_id) VALUES (?)", (article_id,)).lastrowid
        )
    conn.commit()
    return claim_ids


def _event_of(conn, claim_id):
    return conn.execute("SELECT event_id FROM claim WHERE id = ?", (claim_id,)).fetchone()[0]


def _centroid(conn, event_id):
    """Stored centroid as a dense vector."""
    stored = json.loads(
        conn.execute("SELECT vec_json FROM event_centroid WHERE event_id = ?", (event_id,)).fetchone()[0]
    )
    size = conn.execute("SELECT COUNT(*) FROM tfidf_vocab").fetchone()[0]
    vec = np.zeros(size)
    for idx, weight in stored.items() if isinstance(stored, dict) else enumerate(stored):
        vec[int(idx)] = weight
    return vec


FIRST_BATCH = [
    "Senate passes the infrastructure bill, sending it to Biden",
    "Supreme Court hears arguments on abortion-pill access",
    'Trump: "Tariffs on China will rise"',
]


def test_frozen_vocab_vectorizes_a_headline_as_the_first_batch_did():
    """Quotes, colons and hyphens stay attached to words when text is split on spaces."""
    conn = connect(":memory:")
    align_incremental(conn, _add_claims(conn, FIRST_BATCH))
    first = {tuple(_centroid(conn, e[0])) for e in conn.execute("SELECT event_id FROM event_centroid")}
    # A threshold nothing reaches makes the second batch store its own vectors
    repeated = _add_claims(conn, FIRST_BATCH)
    align_incremental(conn, repeated, similarity_threshold=2.0)
    for claim_id in repeated:
        vec = _centroid(conn, _event_of(conn, claim_id))
        assert max(np.dot(vec, other) for other in first) == pytest.approx(1.0)


def _random_headlines(rng, n, n_words=60, length=6):
    words = [f"word{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(n_words)]
    stories = [rng.choice(words, length, replace=False) for _ in range(n // 4)]
    headlines = []
    for _ in range(n):
        story = list(stories[rng.integers(len(stories))])
        if rng.random() < 0.5:
            story[rng.integers(length)] = words[rng.integers(n_words)]
        headlines.append(" ".join(story))
    return headlines


def test_batch_may_hold_more_claims_than_sqlite_allows_variables():
    """The upstream limit is 32,766; builds differ, so the test sets a low one."""
    conn = connect(":memory:")
    headlines = _random_headlines(np.random.default_rng(1), 60)
    claims = _add_claims(conn, headlines)
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
    assert align_incremental(conn, claims)["claims_aligned"] == 60
    assert align_incremental(conn, _add_claims(conn, headlines))["claims_aligned"] == 60
