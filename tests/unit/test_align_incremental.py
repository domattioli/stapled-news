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


BILL = [
    "Senate passes the infrastructure bill, sending it to Biden",
    "Senate passes infrastructure bill, sending it to Biden",
    "Senate passes the infrastructure bill, sending it to Joe Biden",
]
STORM = ["Hurricane hits the Florida coast, thousands flee", "Hurricane hits Florida coast; thousands flee"]
OTHER = ["Supreme Court hears arguments on abortion pill access", "Trump tariffs on China will rise"]


def test_claims_of_one_batch_share_an_event():
    """In the first batch, which fits the vocab, and in later ones."""
    conn = connect(":memory:")
    first = _add_claims(conn, BILL + OTHER + STORM[:1])
    result = align_incremental(conn, first)
    events = [_event_of(conn, claim_id) for claim_id in first]
    assert len(set(events[:3])) == 1
    assert len(set(events)) == 4
    assert result == {"events_created": 4, "claims_aligned": 6, "claims_unaligned": 0}

    # "court hears tariffs" shares terms with old events, but none is close enough
    second = _add_claims(conn, ["Court hears China tariffs access", "Court hears China tariffs access"])
    result = align_incremental(conn, second)
    new = [_event_of(conn, claim_id) for claim_id in second]
    assert new[0] == new[1]
    assert new[0] not in events
    assert result["events_created"] == 1


def test_events_created_does_not_count_events_that_were_joined():
    conn = connect(":memory:")
    first = _add_claims(conn, BILL[:1] + OTHER + STORM[:1])
    assert align_incremental(conn, first)["events_created"] == 4
    second = _add_claims(conn, BILL[1:] + STORM[1:])
    result = align_incremental(conn, second)
    assert result == {"events_created": 0, "claims_aligned": 3, "claims_unaligned": 0}
    assert conn.execute("SELECT COUNT(*) FROM event").fetchone()[0] == 4
    assert [_event_of(conn, c) for c in second] == [_event_of(conn, first[i]) for i in (0, 0, 3)]


def test_centroid_is_the_mean_of_the_claims_of_the_event():
    conn = connect(":memory:")
    first = _add_claims(conn, BILL[:1] + OTHER + STORM[:1])
    align_incremental(conn, first)
    bill = _event_of(conn, first[0])
    founder = _centroid(conn, bill)
    # Vectors of the later headlines, each in an event of its own
    others = connect(":memory:")
    align_incremental(others, _add_claims(others, BILL[:1] + OTHER + STORM[:1]))
    alone = _add_claims(others, BILL[1:])
    align_incremental(others, alone, similarity_threshold=2.0)
    vectors = [founder] + [_centroid(others, _event_of(others, c)) for c in alone]

    align_incremental(conn, _add_claims(conn, BILL[1:2]))
    align_incremental(conn, _add_claims(conn, BILL[2:]))
    assert conn.execute("SELECT n FROM event_centroid WHERE event_id = ?", (bill,)).fetchone()[0] == 3
    assert _centroid(conn, bill) == pytest.approx(np.mean(vectors, axis=0))
    assert not np.allclose(vectors[0], vectors[2])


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


def test_grouping_does_not_depend_on_how_the_stream_is_cut_into_batches():
    """After the vocab is frozen, 700 claims in one batch or in many give the same events."""
    headlines = _random_headlines(np.random.default_rng(0), 700)
    groupings = []
    for size in (700, 90):
        conn = connect(":memory:")
        align_incremental(conn, _add_claims(conn, headlines[:200]))
        claims = _add_claims(conn, headlines)
        created = [
            align_incremental(conn, claims[i : i + size])["events_created"] for i in range(0, 700, size)
        ]
        groupings.append(([_event_of(conn, c) for c in claims], sum(created)))
    assert groupings[0] == groupings[1]
    assert 100 < len(set(groupings[0][0])) < 400


def test_chain_of_similar_headlines_is_not_one_event():
    """
    Each headline keeps four of the five words of the one before, so neighbours match
    and the ends have no word in common.
    """
    words = ["senate", "budget", "tariff", "border", "court", "storm", "rescue", "vaccine", "strike", "merger", "festival", "comet"]
    chain = [" ".join(words[i : i + 5]) for i in range(8)]
    conn = connect(":memory:")
    claims = _add_claims(conn, chain + OTHER)
    align_incremental(conn, claims, similarity_threshold=0.5)
    events = [_event_of(conn, c) for c in claims]
    assert events[0] == events[1]
    assert events[0] != events[7]


def test_centroids_stored_as_dense_lists_are_still_read():
    conn = connect(":memory:")
    first = _add_claims(conn, BILL[:1] + OTHER + STORM[:1])
    align_incremental(conn, first)
    for (event_id,) in conn.execute("SELECT event_id FROM event_centroid").fetchall():
        conn.execute(
            "UPDATE event_centroid SET vec_json = ? WHERE event_id = ?",
            (json.dumps(_centroid(conn, event_id).tolist()), event_id),
        )
    second = _add_claims(conn, STORM[1:])
    assert align_incremental(conn, second)["events_created"] == 0
    assert _event_of(conn, second[0]) == _event_of(conn, first[3])


def test_batch_may_hold_more_claims_than_sqlite_allows_variables():
    """The upstream limit is 32,766; builds differ, so the test sets a low one."""
    conn = connect(":memory:")
    headlines = _random_headlines(np.random.default_rng(1), 60)
    claims = _add_claims(conn, headlines)
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
    assert align_incremental(conn, claims)["claims_aligned"] == 60
    assert align_incremental(conn, _add_claims(conn, headlines))["claims_aligned"] == 60
