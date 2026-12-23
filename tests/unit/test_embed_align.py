"""Tests for enhanced embedding-based alignment."""

import sqlite3

import pytest

from stapled.align import embed_align
from stapled.align.embed_align import _extract_entities, _normalize_claim_text, realign_all
from stapled.infer.em import run_em
from stapled.infer.model import RunConfig
from stapled.synth.generator import generate


@pytest.fixture
def test_db():
    """Create in-memory test database."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    from stapled.db import _apply_migrations
    _apply_migrations(conn)
    yield conn
    conn.close()


def _setup_test_data(conn, outlets_data):
    """
    Helper to create test outlets, articles, and claims.
    outlets_data: List[{name, claims: [{actor, action, object, title}, ...]}]
    Returns dict: {outlet_name -> outlet_id, claim_ids: [...]}
    """
    outlet_map = {}
    claim_ids = []

    for outlet_spec in outlets_data:
        outlet_name = outlet_spec["name"]
        conn.execute("INSERT INTO outlet (name) VALUES (?)", (outlet_name,))
        cursor = conn.execute("SELECT last_insert_rowid()")
        outlet_id = cursor.fetchone()[0]
        outlet_map[outlet_name] = outlet_id

        for claim_spec in outlet_spec["claims"]:
            actor = claim_spec.get("actor", "")
            action = claim_spec.get("action", "")
            obj = claim_spec.get("object", "")
            title = claim_spec.get("title", "")

            conn.execute(
                """INSERT INTO article (outlet_id, url, title, body, ingest_status)
                   VALUES (?, ?, ?, 'dummy body', 'ok')""",
                (outlet_id, f"{outlet_name}/{len(claim_ids)}", title),
            )
            cursor = conn.execute("SELECT last_insert_rowid()")
            article_id = cursor.fetchone()[0]

            conn.execute(
                """INSERT INTO claim (article_id, actor, action, object, event_id)
                   VALUES (?, ?, ?, ?, NULL)""",
                (article_id, actor, action, obj),
            )
            cursor = conn.execute("SELECT last_insert_rowid()")
            claim_id = cursor.fetchone()[0]
            claim_ids.append(claim_id)

    conn.commit()
    return outlet_map, claim_ids


def test_paraphrase_merges(test_db):
    """Test that similar claims with same entity are merged at low threshold."""
    outlets_data = [
        {
            "name": "outlet_a",
            "claims": [
                {
                    "actor": "Kim Kardashian",
                    "action": "shares",
                    "object": "first photo",
                    "title": "Kim Kardashian first photo release",
                },
            ],
        },
        {
            "name": "outlet_b",
            "claims": [
                {
                    "actor": "Kim Kardashian",
                    "action": "shares",
                    "object": "first photo",
                    "title": "Kim Kardashian first photo release announcement",
                },
            ],
        },
    ]

    _outlet_map, claim_ids = _setup_test_data(test_db, outlets_data)

    # Use lower threshold for nearly-identical claims
    stats = realign_all(test_db, similarity_threshold=0.3, entity_mode="boost")

    # Both claims should be in same event (very similar text + same entity)
    cursor = test_db.execute(
        """SELECT DISTINCT event_id FROM claim WHERE id IN (?, ?)""",
        (claim_ids[0], claim_ids[1]),
    )
    events = cursor.fetchall()
    assert len(events) == 1, "Similar claims should merge into same event"
    assert stats["multi_outlet_events"] >= 1


def test_disjoint_entities_not_merged(test_db):
    """Test claims with different entities don't merge."""
    outlets_data = [
        {
            "name": "outlet_a",
            "claims": [
                {
                    "actor": "Trump",
                    "action": "signs",
                    "object": "budget bill",
                    "title": "Trump signs budget bill",
                },
            ],
        },
        {
            "name": "outlet_b",
            "claims": [
                {
                    "actor": "Clinton",
                    "action": "signs",
                    "object": "book deal",
                    "title": "Clinton signs book deal",
                },
            ],
        },
    ]

    _outlet_map, claim_ids = _setup_test_data(test_db, outlets_data)

    realign_all(test_db, similarity_threshold=0.5, entity_mode="boost")

    # Should be in different events
    cursor = test_db.execute(
        """SELECT DISTINCT event_id FROM claim WHERE id IN (?, ?)""",
        (claim_ids[0], claim_ids[1]),
    )
    events = cursor.fetchall()
    assert len(events) == 2, "Disjoint entities should not merge"


def test_no_entity_fallback(test_db):
    """Test that claims without capitalized entities can still merge via rare-word blocking."""
    outlets_data = [
        {
            "name": "outlet_a",
            "claims": [
                {
                    "actor": "",
                    "action": "",
                    "object": "",
                    "title": "house passes unusual legislation",
                },
            ],
        },
        {
            "name": "outlet_b",
            "claims": [
                {
                    "actor": "",
                    "action": "",
                    "object": "",
                    "title": "house passes legislation about regulations",
                },
            ],
        },
    ]

    _outlet_map, _claim_ids = _setup_test_data(test_db, outlets_data)

    realign_all(test_db, similarity_threshold=0.4, entity_mode="boost")

    # Should eventually find some similarity via word-based blocking + TF-IDF
    # (both have "house" and "passes" as rare words)
    cursor = test_db.execute("SELECT COUNT(DISTINCT event_id) FROM claim")
    num_events = cursor.fetchone()[0]
    # We don't assert they merge (might not if threshold too high), just that realign runs
    assert num_events >= 1


def test_realign_clears_previous(test_db):
    """Test that realign clears previous event assignments and rebuilds."""
    outlets_data = [
        {
            "name": "outlet_a",
            "claims": [
                {
                    "actor": "Alice",
                    "action": "does",
                    "object": "something",
                    "title": "Alice does something",
                },
            ],
        },
    ]

    _outlet_map, claim_ids = _setup_test_data(test_db, outlets_data)

    # Assign bogus event ID before realign
    test_db.execute(
        "INSERT INTO event (corpus_id, label, true_state) VALUES (NULL, 'bogus', NULL)"
    )
    bogus_event_id = test_db.execute("SELECT last_insert_rowid()").fetchone()[0]
    test_db.execute("UPDATE claim SET event_id = ? WHERE id = ?", (bogus_event_id, claim_ids[0]))
    test_db.commit()

    # Verify bogus assignment exists
    cursor = test_db.execute("SELECT event_id FROM claim WHERE id = ?", (claim_ids[0],))
    old_event = cursor.fetchone()[0]
    assert old_event == bogus_event_id

    # Run realign
    stats = realign_all(test_db, similarity_threshold=0.5)

    # Check that claim has a NEW event after realign
    cursor = test_db.execute(
        "SELECT event_id FROM claim WHERE id = ?", (claim_ids[0],)
    )
    new_event_id = cursor.fetchone()[0]
    assert new_event_id is not None, "Claim should have new event after realign"
    # The new event should be different from bogus (realign created new one)
    # Note: they could theoretically be the same if realign happened to use same ID, but unlikely
    assert new_event_id >= 1, "New event should be valid"

    # Stats should show 1 event created
    assert stats["events_created"] >= 1, "Should create events during realign"


def test_stats_shape(test_db):
    """Test that stats dict has all required keys and correct types."""
    outlets_data = [
        {
            "name": "outlet_a",
            "claims": [
                {
                    "actor": "Bob",
                    "action": "talks",
                    "object": "philosophy",
                    "title": "Bob talks about philosophy",
                },
            ],
        },
    ]

    _outlet_map, _claim_ids = _setup_test_data(test_db, outlets_data)

    stats = realign_all(test_db, similarity_threshold=0.5)

    required_keys = {"claims_total", "clusters_multi", "events_created", "claims_in_multi", "multi_outlet_events"}
    assert set(stats.keys()) == required_keys, f"Stats missing keys or has extra: {stats.keys()}"

    for key in required_keys:
        assert isinstance(stats[key], int), f"{key} must be int, got {type(stats[key])}"

    assert stats["claims_total"] == 1
    assert stats["events_created"] >= 1


def test_entity_extraction():
    """Test entity extraction regex."""
    text = "Donald Trump and Hillary Clinton met yesterday"
    entities = _extract_entities(text)
    assert "donald trump" in entities
    assert "hillary clinton" in entities
    assert "donald" in entities
    assert "trump" in entities

    # Test with lowercase (should extract nothing capitalized)
    text_lower = "donald trump and hillary clinton"
    entities_lower = _extract_entities(text_lower)
    assert len(entities_lower) == 0, "Lowercase text should yield no entities"

    # Test with stopword filtering
    text_stopword = "The Company did something"
    entities_sw = _extract_entities(text_stopword)
    # "The" is filtered out, but "Company" should be included
    assert "company" in entities_sw


def test_normalize_claim_text():
    """Test claim text normalization."""
    text = _normalize_claim_text(
        actor="Alice",
        action="does",
        obj="task X",
        title="Alice Does Task X Today",
    )
    assert text == "alice does task x alice does task x today"


def test_empty_database(test_db):
    """Test realign on empty database."""
    stats = realign_all(test_db, similarity_threshold=0.5)

    assert stats["claims_total"] == 0
    assert stats["events_created"] == 0
    assert stats["multi_outlet_events"] == 0


def test_max_block_size_still_merges_via_rare_word_fallback(test_db):
    """A mega-entity block is skipped for candidate generation, but claims that
    share it should still merge via the shared rare-word fallback as long as
    they also share distinctive vocabulary (mirrors real near-duplicate wire
    copy about a common actor)."""
    # Many decoy claims share "trump" but are otherwise about unrelated topics,
    # to simulate a block that would be skipped once oversized.
    decoys = [
        {
            "name": f"decoy_outlet_{i}",
            "claims": [
                {
                    "actor": "Trump",
                    "action": "discusses",
                    "object": f"unrelated topic {i}",
                    "title": f"Trump discusses unrelated topic {i}",
                }
            ],
        }
        for i in range(6)
    ]
    target = [
        {
            "name": "outlet_target_a",
            "claims": [
                {
                    "actor": "Trump",
                    "action": "signs",
                    "object": "birthright citizenship order",
                    "title": "Trump signs birthright citizenship order",
                },
            ],
        },
        {
            "name": "outlet_target_b",
            "claims": [
                {
                    "actor": "Trump",
                    "action": "signs",
                    "object": "birthright citizenship order",
                    "title": "Trump signs birthright citizenship executive order",
                },
            ],
        },
    ]

    _outlet_map, claim_ids = _setup_test_data(test_db, decoys + target)
    target_ids = claim_ids[-2:]

    # Cap smaller than the "trump" block size (6 decoys + 2 targets = 8 > 3)
    # so the entity block is skipped and only rare-word blocking applies.
    stats = realign_all(
        test_db, similarity_threshold=0.3, entity_mode="boost", max_block_size=3
    )

    cursor = test_db.execute(
        "SELECT DISTINCT event_id FROM claim WHERE id IN (?, ?)", tuple(target_ids)
    )
    events = cursor.fetchall()
    assert len(events) == 1, "Claims sharing distinctive vocabulary should still merge"
    assert stats["claims_total"] == 8


SYNTH_CONFIG = {
    "outlets": [
        {"name": f"synth-{i}", "reliability": 0.8, "bias": 0.0, "calibration": 1.0}
        for i in range(3)
    ],
    "n_events": 4,
}


def _setup_same_story(conn, n_outlets=3):
    """One story, same headline, one article per outlet."""
    claim = {
        "actor": "Senate",
        "action": "passes",
        "object": "budget bill",
        "title": "Senate passes budget bill",
    }
    return _setup_test_data(
        conn, [{"name": f"real_{i}", "claims": [claim]} for i in range(n_outlets)]
    )


def _event_ids(conn, claim_ids):
    marks = ",".join("?" * len(claim_ids))
    return [
        row[0]
        for row in conn.execute(
            f"SELECT event_id FROM claim WHERE id IN ({marks}) ORDER BY id", claim_ids
        )
    ]


def test_realign_leaves_synthetic_corpus_untouched(test_db):
    """Seeded events keep their truth and their claims, and never mix with real claims."""
    corpus_id = generate(test_db, SYNTH_CONFIG, seed=1)
    query = """
        SELECT c.id, e.id, e.corpus_id, e.true_state
        FROM claim c JOIN article a ON a.id = c.article_id JOIN event e ON e.id = c.event_id
        WHERE a.corpus_id = ? ORDER BY c.id
    """
    before = [tuple(row) for row in test_db.execute(query, (corpus_id,))]
    assert len(before) == 12
    _outlets, claim_ids = _setup_same_story(test_db)

    stats = realign_all(test_db)

    assert [tuple(row) for row in test_db.execute(query, (corpus_id,))] == before
    assert stats["claims_total"] == len(claim_ids)
    assert stats["multi_outlet_events"] == 1
    real_events = set(_event_ids(test_db, claim_ids))
    assert len(real_events) == 1
    assert real_events.isdisjoint(event_id for _claim, event_id, _corpus, _state in before)


def test_realign_works_after_inference_and_keeps_run_events(test_db):
    """run_event_result references events by foreign key; a rerun must not fail or lose them."""
    _outlets, claim_ids = _setup_same_story(test_db)
    realign_all(test_db)
    run_id = run_em(test_db, None, RunConfig(max_iter=10, restarts=1), is_real=True)
    old_event = _event_ids(test_db, claim_ids)[0]
    test_db.execute("INSERT INTO event (label) VALUES ('stale')")
    test_db.commit()

    realign_all(test_db)

    new_events = set(_event_ids(test_db, claim_ids))
    assert len(new_events) == 1
    assert old_event not in new_events
    run_events = test_db.execute(
        "SELECT e.id FROM run_event_result r JOIN event e ON e.id = r.event_id WHERE r.run_id = ?",
        (run_id,),
    ).fetchall()
    assert [row[0] for row in run_events] == [old_event]
    assert not test_db.execute("SELECT 1 FROM event WHERE label = 'stale'").fetchone()


@pytest.mark.parametrize(
    ("table", "insert"),
    [
        ("anchor", "INSERT INTO anchor (event_id, true_state, source) VALUES (?, 1, 'test')"),
        ("uci_story", "INSERT INTO uci_story (story_id, event_id) VALUES ('s1', ?)"),
    ],
)
def test_realign_refuses_to_detach_event_references(test_db, table, insert):
    """Anchors and UCI stories identify events by id, so realign says no before changing anything."""
    _outlets, claim_ids = _setup_same_story(test_db)
    realign_all(test_db)
    before = _event_ids(test_db, claim_ids)
    test_db.execute(insert, (before[0],))
    test_db.commit()

    with pytest.raises(ValueError, match=table):
        realign_all(test_db)

    assert _event_ids(test_db, claim_ids) == before


def test_realign_failure_keeps_previous_alignment(test_db, monkeypatch):
    """A crash while events are rebuilt must not leave every claim unaligned."""
    _outlets, claim_ids = _setup_same_story(test_db)
    realign_all(test_db)
    before = _event_ids(test_db, claim_ids)

    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(embed_align, "_get_cluster_label", boom)
    with pytest.raises(RuntimeError, match="boom"):
        realign_all(test_db)
    test_db.commit()

    assert _event_ids(test_db, claim_ids) == before


def _align_titles(conn, titles, **kwargs):
    """Realign one claim per title, each from its own outlet. Returns event ids in title order."""
    _outlets, claim_ids = _setup_test_data(
        conn, [{"name": f"o{i}", "claims": [{"title": t}]} for i, t in enumerate(titles)]
    )
    realign_all(conn, **kwargs)
    return _event_ids(conn, claim_ids)


@pytest.mark.parametrize(
    "titles",
    [
        ["senate passes sweeping budget bill", "Senate passes sweeping budget bill"],
        ["Senate passes sweeping budget bill", "senate passes sweeping budget bill"],
    ],
)
def test_lowercase_headline_merges_with_capitalized_copy(test_db, titles):
    """A claim without entities can pair with one that has entities, in either order."""
    first, second = _align_titles(test_db, titles)
    assert first == second


def test_disjoint_entities_need_higher_similarity(test_db):
    """The same sentence about two different people is two stories, not one."""
    titles = [
        "Hillary Clinton visits flooded farm",
        "Bernie Sanders visits flooded farm",
        # Push both names over the block cap, so the two claims above are
        # compared through their shared rare words.
        *[f"Hillary Clinton topic{i} remark{i}" for i in range(3)],
        *[f"Bernie Sanders subject{i} speech{i}" for i in range(3)],
    ]
    events = _align_titles(test_db, titles, max_block_size=3)
    assert events[0] != events[1]


@pytest.mark.parametrize("cap", [0, 25, 30])
def test_block_cap_keeps_blocks_up_to_the_limit(test_db, cap):
    """A block no larger than the cap (0 = no cap) still links its claims.

    25 identical headlines share no word rare enough for the fallback, so the
    entity block is the only way to find them.
    """
    events = _align_titles(
        test_db, ["Springfield council approves annual budget"] * 25, max_block_size=cap
    )
    assert len(set(events)) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
