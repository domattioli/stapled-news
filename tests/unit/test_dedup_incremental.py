"""Unit tests for incremental dedup."""

import random
import sqlite3

import pytest

from stapled.db import connect
from stapled.ingest import dedup
from stapled.ingest.dedup import dedup_articles
from stapled.ingest.stream import dedup_new_articles

STORY = "Senate passes sweeping budget bill after marathon overnight session in Washington"
OTHER = "Governor signs new water rights compact with three neighboring western states today"


def test_dedup_new_articles_creates_buckets(tmp_path):
    """Test dedup_new_articles creates simhash_bucket entries."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Create outlet
    cursor = conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('TestOutlet', 0)")
    outlet_id = cursor.lastrowid

    # Create 2 articles
    article_ids = []
    for i in range(2):
        cursor = conn.execute(
            "INSERT INTO article (outlet_id, corpus_id, url, body, ingest_status) VALUES (?, NULL, ?, ?, 'ok')",
            (outlet_id, f"http://ex.com/{i}", f"Article body {i}"),
        )
        article_ids.append(cursor.lastrowid)

    conn.commit()

    # Call dedup_new_articles
    dedup_new_articles(conn, article_ids)

    # Check: simhash_bucket should have 2 * 4 = 8 entries (4 bands per article)
    cursor = conn.execute("SELECT COUNT(*) FROM simhash_bucket")
    count = cursor.fetchone()[0]
    assert count == 8

    # Check: both articles are in the buckets
    cursor = conn.execute("SELECT COUNT(DISTINCT article_id) FROM simhash_bucket")
    distinct = cursor.fetchone()[0]
    assert distinct == 2


def test_dedup_new_articles_band_distribution(tmp_path):
    """Test dedup_new_articles distributes across 4 bands."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    cursor = conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('Out1', 0)")
    outlet_id = cursor.lastrowid

    cursor = conn.execute(
        "INSERT INTO article (outlet_id, corpus_id, url, body, ingest_status) VALUES (?, NULL, ?, ?, 'ok')",
        (outlet_id, "http://ex.com/1", "Test body for article one"),
    )
    article_id = cursor.lastrowid
    conn.commit()

    dedup_new_articles(conn, [article_id])

    # Check bands 0-3 are populated
    for band in range(4):
        cursor = conn.execute(
            "SELECT COUNT(*) FROM simhash_bucket WHERE band = ? AND article_id = ?",
            (band, article_id),
        )
        count = cursor.fetchone()[0]
        assert count == 1, f"Band {band} should have 1 entry"


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "stream.db"))
    c.execute("INSERT INTO outlet (id, name) VALUES (1, 'o')")
    yield c
    c.close()


def _add(conn, *bodies):
    n = conn.execute("SELECT COUNT(*) FROM article").fetchone()[0]
    return [
        conn.execute(
            "INSERT INTO article (outlet_id, url, title, body) VALUES (1, ?, 't', ?)",
            (f"u{n + i}", body),
        ).lastrowid
        for i, body in enumerate(bodies)
    ]


def _clusters(conn):
    return dict(map(tuple, conn.execute("SELECT id, dedup_cluster_id FROM article")))


def _partition(conn):
    groups = {}
    for article_id, cluster in _clusters(conn).items():
        if cluster is not None:
            groups.setdefault(cluster, set()).add(article_id)
    return {frozenset(g) for g in groups.values()}


def test_streamed_copies_get_a_cluster(conn):
    """Buckets were written but never read, so dedup_cluster_id stayed NULL."""
    first = _add(conn, STORY, OTHER)
    dedup_new_articles(conn, first)
    assert _partition(conn) == set()

    second = _add(conn, STORY)  # arrives in a later batch
    dedup_new_articles(conn, second)
    assert _partition(conn) == {frozenset([first[0], second[0]])}


def test_streamed_copy_joins_story_loaded_without_streaming(conn):
    loaded = _add(conn, STORY, STORY, OTHER)
    dedup_articles(conn)
    copy = _add(conn, STORY)
    dedup_new_articles(conn, copy)
    assert _partition(conn) == {frozenset(loaded[:2] + copy)}


def test_stories_loaded_without_streaming_are_compared_with_each_other(conn, monkeypatch):
    """a and d are copies, each streamed article copies one of them: one cluster, not two."""
    hashes = {"a": 0, "d": 0b111111, "b": 1 << 63, "c": 0b111111 | 1 << 62}
    monkeypatch.setattr(dedup, "_simhash", hashes.__getitem__)
    loaded = _add(conn, "a", "d")
    streamed = _add(conn, "b", "c")
    dedup_new_articles(conn, streamed)
    assert _partition(conn) == {frozenset(loaded + streamed)}


def test_passing_a_clustered_article_again_keeps_its_cluster_whole(conn):
    """train_stream passes the ids of articles it has already stored."""
    old = _add(conn, STORY, STORY)
    dedup_articles(conn)
    story = _clusters(conn)[old[0]]
    new = _add(conn, STORY)
    for _ in range(2):
        dedup_new_articles(conn, old[:1] + new)
        assert {_clusters(conn)[i] for i in old + new} == {story}


def test_batch_larger_than_sqlite_variable_limit(conn):
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 50)
    ids = _add(conn, *[f"{STORY} {i}" for i in range(60)], STORY, STORY)
    dedup_new_articles(conn, ids)
    assert any(set(ids[-2:]) <= g for g in _partition(conn))


@pytest.mark.parametrize("seed", range(8))
def test_streaming_in_batches_matches_one_batch_run(tmp_path, monkeypatch, seed):
    """Same articles, same clusters, whatever the split into batches."""
    monkeypatch.setattr(dedup, "_simhash", lambda body: int(body, 16))
    rng = random.Random(seed)
    hashes = [rng.getrandbits(64) for _ in range(3)]
    while len(hashes) < 60:
        h = rng.choice(hashes)
        for _ in range(rng.randint(0, 5)):
            h ^= 1 << rng.randrange(20)
        hashes.append(h)
    rng.shuffle(hashes)
    bodies = [f"{h:x}" for h in hashes]

    conns = [connect(str(tmp_path / name)) for name in ("batch.db", "stream.db")]
    for c in conns:
        c.execute("INSERT INTO outlet (id, name) VALUES (1, 'o')")
    batch, stream = conns
    _add(batch, *bodies)
    dedup_articles(batch)

    i = 0
    while i < len(bodies):
        size = rng.randint(1, 20)
        dedup_new_articles(stream, _add(stream, *bodies[i:i + size]))
        i += size
    assert _partition(stream) == _partition(batch) != set()
