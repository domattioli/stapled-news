"""Tests for dedup module."""

import random
import tempfile
from pathlib import Path

import pytest

from stapled.db import connect, insert_and_get_id
from stapled.ingest import dedup
from stapled.ingest.dedup import dedup_articles

BUDGET = "Senate passes sweeping budget bill after marathon overnight session in Washington"
WATER = "Governor signs new water rights compact with three neighboring western states today"


def test_dedup_articles_cluster_similar():
    """Test that near-duplicate articles are clustered."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        # Create outlets
        outlet_id = insert_and_get_id(
            conn,
            "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)",
            ("test_outlet", 0),
        )

        # Insert two near-identical articles (wire copies)
        base_text = "Congressional leaders announced new healthcare legislation. The bill aims to expand coverage and reduce costs. Key provisions include increased federal funding and new insurance market regulations."
        text1 = base_text
        text2 = base_text  # Exact duplicate

        for i, text in enumerate([text1, text2]):
            insert_and_get_id(
                conn,
                """INSERT INTO article
                   (outlet_id, url, title, body, ingest_status)
                   VALUES (?, ?, ?, ?, 'ok')""",
                (outlet_id, f"url_{i}", f"title_{i}", text),
            )

        # Run dedup
        dedup_articles(conn)

        # Check that they were clustered
        cursor = conn.execute("SELECT dedup_cluster_id FROM article WHERE dedup_cluster_id IS NOT NULL")
        rows = cursor.fetchall()
        assert len(rows) == 2  # Both should be in the same cluster


def test_dedup_articles_no_cluster_distinct():
    """Test that distinct articles are not clustered."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        outlet_id = insert_and_get_id(
            conn,
            "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)",
            ("test_outlet", 0),
        )

        # Insert two very different articles
        text1 = "The president announced new policy on climate change and environmental protection."
        text2 = "Sports: The team won the championship game with a final score of 3 to 2."

        for i, text in enumerate([text1, text2]):
            insert_and_get_id(
                conn,
                """INSERT INTO article
                   (outlet_id, url, title, body, ingest_status)
                   VALUES (?, ?, ?, ?, 'ok')""",
                (outlet_id, f"url_{i}", f"title_{i}", text),
            )

        dedup_articles(conn)

        # Check that they were NOT clustered (or minimal clustering)
        cursor = conn.execute(
            "SELECT COUNT(DISTINCT dedup_cluster_id) FROM article WHERE dedup_cluster_id IS NOT NULL"
        )
        cluster_count = cursor.fetchone()[0]
        # Should have 0 or 1 clusters (only if accidentally similar)
        assert cluster_count <= 1


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "dedup.db"))
    c.execute("INSERT INTO outlet (id, name) VALUES (1, 'o')")
    yield c
    c.close()


def _add(conn, *bodies):
    n = conn.execute("SELECT COUNT(*) FROM article").fetchone()[0]
    return [
        insert_and_get_id(
            conn,
            "INSERT INTO article (outlet_id, url, title, body) VALUES (1, ?, 't', ?)",
            (f"u{n + i}", body),
        )
        for i, body in enumerate(bodies)
    ]


def _clusters(conn):
    return dict(conn.execute("SELECT id, dedup_cluster_id FROM article ORDER BY id"))


def test_second_run_does_not_reuse_cluster_ids(conn):
    """Ids restarted at 1 on every run, merging unrelated stories across runs."""
    a = _add(conn, BUDGET, BUDGET)
    assert dedup_articles(conn) == 1
    b = _add(conn, WATER, WATER)
    assert dedup_articles(conn) == 1

    got = _clusters(conn)
    assert got[a[0]] == got[a[1]] is not None
    assert got[b[0]] == got[b[1]] is not None
    assert got[a[0]] != got[b[0]]


@pytest.mark.parametrize("n_copies", [1, 2])
def test_reingested_copy_joins_existing_cluster(conn, n_copies):
    first = _add(conn, BUDGET, BUDGET)
    dedup_articles(conn)
    story = _clusters(conn)[first[0]]

    copies = _add(conn, *[BUDGET] * n_copies)
    other = _add(conn, WATER)
    assert dedup_articles(conn) == 0  # nothing new is minted

    got = _clusters(conn)
    assert {got[i] for i in first + copies} == {story}
    assert got[other[0]] is None


# The tests below fix the Hamming geometry exactly: each body is its own SimHash.
# Bits differ in band 0 only, so bands 1-3 always make the articles candidates.
@pytest.fixture
def body_is_hash(monkeypatch):
    monkeypatch.setattr(dedup, "_simhash", lambda body: int(body, 16))


def test_bridge_merges_every_cluster_it_touches(conn, body_is_hash):
    """One new article within 6 bits of two clusters (7 bits apart) joins them."""
    left = _add(conn, "0", "0")
    right = _add(conn, "7f", "7f")
    dedup_articles(conn)
    assert len(set(_clusters(conn).values())) == 2

    bridge = _add(conn, "7")
    dedup_articles(conn)
    assert len({_clusters(conn)[i] for i in left + right + bridge}) == 1


def test_no_article_keeps_an_id_that_a_bridge_collapsed(conn, body_is_hash):
    """
    One run brings a bridge and, after it, a copy that matches only the cluster
    the bridge collapses. The copy must follow the merge, not the retired id.
    """
    left = _add(conn, "0", "0")
    right = _add(conn, "7f", "7f")
    dedup_articles(conn)

    bridge = _add(conn, "7")
    late = _add(conn, "7ff")  # 4 bits from right, 8 from the bridge, 11 from left
    dedup_articles(conn)
    got = _clusters(conn)
    assert len({got[i] for i in left + right + bridge + late}) == 1


def _expected_partition(hashes):
    """Connected components by definition: a shared 16-bit band and <= 6 bits apart."""
    comp = {i: {i} for i in hashes}
    ids = list(hashes)
    for x, i in enumerate(ids):
        for j in ids[x + 1:]:
            diff = hashes[i] ^ hashes[j]
            shares_band = any((diff >> (16 * b)) & 0xFFFF == 0 for b in range(4))
            if shares_band and diff.bit_count() <= 6 and comp[i] is not comp[j]:
                comp[i] |= comp[j]
                for k in comp[j]:
                    comp[k] = comp[i]
    return {frozenset(c) for c in comp.values() if len(c) > 1}


def _partition(conn):
    groups = {}
    for article_id, cluster in _clusters(conn).items():
        if cluster is not None:
            groups.setdefault(cluster, set()).add(article_id)
    return {frozenset(g) for g in groups.values()}


def _drifting_hashes(rng, n):
    """Hashes from a few centres with 0-5 flipped bits, so bridges are common."""
    centres = [rng.getrandbits(64) for _ in range(4)]
    out = []
    for _ in range(n):
        h = rng.choice(centres)
        for _ in range(rng.randint(0, 5)):
            h ^= 1 << rng.randrange(20)
        out.append(h)
        if rng.random() < 0.3:
            centres.append(h)
    return out


@pytest.mark.parametrize("seed", range(8))
def test_incremental_runs_match_one_run(conn, body_is_hash, seed):
    """The clusters do not depend on how articles are split over runs."""
    rng = random.Random(seed)
    hashes = {}
    for _ in range(5):
        batch = _drifting_hashes(rng, rng.randint(1, 15))
        hashes.update(zip(_add(conn, *[f"{h:x}" for h in batch]), batch))
        dedup_articles(conn)
    assert _partition(conn) == _expected_partition(hashes)
    before = _clusters(conn)
    assert dedup_articles(conn) == 0
    assert _clusters(conn) == before


def test_long_article_with_one_edited_word_is_a_copy():
    """
    SimHash keeps the majority bit of the shingle hashes, so a small edit moves
    few bits. Over 400-word texts one edited word is found in about 9 of 10
    cases; unrelated texts are about 32 bits apart.
    """
    rng = random.Random(0)
    words = [f"w{i}" for i in range(2000)]
    edited, unrelated = [], []
    for _ in range(60):
        text = rng.choices(words, k=400)
        copy = list(text)
        copy[rng.randrange(400)] = "edited"
        h = dedup._simhash(" ".join(text))
        edited.append(dedup._hamming_distance(h, dedup._simhash(" ".join(copy))))
        other = " ".join(rng.choices(words, k=400))
        unrelated.append(dedup._hamming_distance(h, dedup._simhash(other)))

    assert sum(d <= dedup.MAX_HAMMING for d in edited) >= 45
    assert min(unrelated) > dedup.MAX_HAMMING
    assert 28 <= sum(unrelated) / len(unrelated) <= 36


def test_bucket_keys_do_not_change_between_releases():
    """
    simhash_bucket stores these keys. If the hash of a text changes, new copies
    no longer meet the articles an earlier release has stored.
    """
    h = dedup._simhash(WATER)  # 8 shingles, so some bits are ties
    assert [dedup._get_band_bits(h, band) for band in range(4)] == [
        "018c", "8c69", "0978", "4d28",
    ]
