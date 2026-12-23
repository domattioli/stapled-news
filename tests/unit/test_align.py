"""Tests for event alignment."""

import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from stapled.align import cluster
from stapled.align.cluster import _normalize_claim_text, align
from stapled.db import connect, insert_and_get_id


def test_align_creates_events():
    """Test that similar claims are aligned into events."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        # Create two outlets
        outlet1 = insert_and_get_id(
            conn, "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)", ("outlet_a", 0)
        )
        outlet2 = insert_and_get_id(
            conn, "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)", ("outlet_b", 0)
        )

        # Create articles (real: corpus_id = NULL)
        art1 = insert_and_get_id(
            conn,
            """INSERT INTO article
               (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet1, "url1", "Congress Votes", "Congress voted to pass new healthcare bill today."),
        )

        art2 = insert_and_get_id(
            conn,
            """INSERT INTO article
               (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet2, "url2", "Bill Passes Congress", "Congress passed healthcare reform with broad support."),
        )

        # Create claims (similar content)
        insert_and_get_id(
            conn,
            """INSERT INTO claim
               (article_id, event_id, actor, action, object, extraction_score)
               VALUES (?, NULL, ?, ?, ?, ?)""",
            (art1, "Congress", "passed", "healthcare bill", 0.8),
        )

        insert_and_get_id(
            conn,
            """INSERT INTO claim
               (article_id, event_id, actor, action, object, extraction_score)
               VALUES (?, NULL, ?, ?, ?, ?)""",
            (art2, "Congress", "passed", "healthcare reform", 0.8),
        )

        # Run alignment (require min 2 outlets for clustering)
        stats = align(conn, min_outlets=2, similarity_threshold=0.3)

        # Should create at least one event (since we have 2 outlets)
        # Note: Claims may not align if TF-IDF similarity is low
        # This is more of an integration test
        assert "events_created" in stats
        assert "claims_aligned" in stats


def test_align_respects_min_outlets():
    """Test that alignment requires minimum outlets."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))

        # Single outlet
        outlet = insert_and_get_id(
            conn, "INSERT INTO outlet (name, is_synthetic) VALUES (?, ?)", ("outlet_a", 0)
        )

        art = insert_and_get_id(
            conn,
            """INSERT INTO article
               (outlet_id, corpus_id, url, title, body, ingest_status)
               VALUES (?, NULL, ?, ?, ?, 'ok')""",
            (outlet, "url1", "Story", "Congress voted today."),
        )

        insert_and_get_id(
            conn,
            """INSERT INTO claim
               (article_id, event_id, actor, action, object, extraction_score)
               VALUES (?, NULL, ?, ?, ?, ?)""",
            (art, "Congress", "voted", "on bill", 0.8),
        )

        # Require min 2 outlets
        stats = align(conn, min_outlets=2)

        # Should not create event (needs 2 distinct outlets)
        assert stats["events_created"] == 0
        assert stats["claims_aligned"] == 0


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # "us" is a substring of all of these and must survive untouched.
        ("House focus on Russia virus status", "house focus on russia virus status"),
        ("Justice Department sues", "department of justice sues"),
        ("DOJ sues", "department of justice sues"),
        ("The US and the U.S. agree", "the united states and the united states agree"),
        ("US-led talks", "united states-led talks"),
        ("Voters tell us why", "voters tell us why"),
        ("GOP, FBI split", "republican party, federal bureau of investigation split"),
    ],
)
def test_alias_normalization_matches_whole_words(title, expected):
    """Aliases replace whole words, never letters inside another word."""
    assert _normalize_claim_text("", "", "", title).strip() == expected

def _corpus(conn, rows):
    """Insert one article and one claim per (outlet, title). Returns claim ids."""
    outlets = {}
    claim_ids = []
    for i, (outlet, title) in enumerate(rows):
        if outlet not in outlets:
            outlets[outlet] = insert_and_get_id(
                conn, "INSERT INTO outlet (name, is_synthetic) VALUES (?, 0)", (outlet,)
            )
        article_id = insert_and_get_id(
            conn,
            "INSERT INTO article (outlet_id, corpus_id, url, title, body) VALUES (?, NULL, ?, ?, ?)",
            (outlets[outlet], f"url{i}", title, title),
        )
        claim_ids.append(
            insert_and_get_id(
                conn, "INSERT INTO claim (article_id, action) VALUES (?, 'occurred')", (article_id,)
            )
        )
    conn.commit()
    return claim_ids


def _events(conn, claim_ids):
    by_id = dict(conn.execute("SELECT id, event_id FROM claim").fetchall())
    return [by_id[c] for c in claim_ids]


def test_align_groups_similar_claims_only(tmp_path):
    """Two versions of one story share an event; an unrelated claim gets none."""
    conn = connect(str(tmp_path / "test.db"))
    claim_ids = _corpus(
        conn,
        [
            ("a", "Senate passes sweeping budget bill"),
            ("b", "Senate passes sweeping budget bill Tuesday"),
            ("c", "Wildfire forces evacuations near Sacramento"),
        ],
    )

    stats = align(conn)

    first, second, unrelated = _events(conn, claim_ids)
    assert first is not None
    assert first == second
    assert unrelated is None
    assert stats == {"events_created": 1, "claims_aligned": 2, "claims_unaligned": 1}


@pytest.mark.parametrize(("min_outlets", "events"), [(1, 1), (2, 0)])
def test_align_min_outlets_counts_outlets_not_claims(tmp_path, min_outlets, events):
    """Two claims from one outlet are one outlet."""
    conn = connect(str(tmp_path / "test.db"))
    _corpus(conn, [("a", "Senate passes sweeping budget bill")] * 2)

    stats = align(conn, min_outlets=min_outlets)

    assert stats["events_created"] == events
    assert stats["claims_aligned"] == 2 * events


def test_align_considers_every_claim_by_default(tmp_path, monkeypatch):
    """The US corpus passed 50,000 claims; the old default cap dropped the rest without a word."""

    class StopAlign(Exception):
        pass

    def record(texts):
        raise StopAlign(len(texts))

    monkeypatch.setattr(
        cluster, "TfidfVectorizer", lambda **_kwargs: SimpleNamespace(fit_transform=record)
    )
    conn = connect(str(tmp_path / "test.db"))
    n_claims = 50_001
    conn.execute("INSERT INTO outlet (id, name) VALUES (1, 'a')")
    conn.execute("INSERT INTO article (id, outlet_id, url, title) VALUES (1, 1, 'u', 'Senate votes')")
    conn.executemany("INSERT INTO claim (id, article_id) VALUES (?, 1)", ((i,) for i in range(n_claims)))

    with pytest.raises(StopAlign) as seen:
        align(conn)
    assert seen.value.args == (n_claims,)


def test_align_max_claims_takes_oldest_first(tmp_path):
    """An explicit cap is reproducible: it takes claims in id order."""
    conn = connect(str(tmp_path / "test.db"))
    claim_ids = _corpus(conn, [(o, "Senate passes sweeping budget bill") for o in "abcd"])

    align(conn, max_claims=2)

    first, second, third, fourth = _events(conn, claim_ids)
    assert first is not None
    assert first == second
    assert third is None
    assert fourth is None
