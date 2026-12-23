"""Unit tests for DB schema and migrations."""

import sqlite3
from pathlib import Path

import pytest

import stapled.db
from stapled.db import _apply_migrations, connect


def test_connect_creates_db(tmp_path):
    """Test that connect() creates database and enables features."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Check WAL mode
    cursor = conn.execute("PRAGMA journal_mode")
    assert cursor.fetchone()[0] == "wal"

    # Check foreign keys enabled
    cursor = conn.execute("PRAGMA foreign_keys")
    assert cursor.fetchone()[0] == 1

    conn.close()


def test_schema_migrations_applied(tmp_path):
    """Test that all tables are created."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Check all tables exist
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
    tables = {row[0] for row in cursor.fetchall()}

    expected_tables = {
        "outlet",
        "article",
        "event",
        "claim",
        "corpus",
        "outlet_truth",
        "inference_run",
        "run_event_result",
        "run_outlet_result",
        "recovery_report",
        "schema_migrations",
    }
    assert expected_tables.issubset(tables)

    conn.close()


def test_outlet_unique_constraint(tmp_path):
    """Test that outlet name is unique."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('test-outlet', 1)")
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('test-outlet', 1)")
        conn.commit()

    conn.close()


def test_article_unique_outlet_url(tmp_path):
    """Test that (outlet_id, url) is unique."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Create outlet
    cursor = conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('outlet1', 1)")
    outlet_id = cursor.lastrowid
    conn.commit()

    # Create article
    conn.execute(
        "INSERT INTO article (outlet_id, url, published_at, title, body, ingest_status) "
        "VALUES (?, ?, '2024-01-01', 'Title', 'Body', 'ok')",
        (outlet_id, "http://example.com/article1"),
    )
    conn.commit()

    # Try duplicate
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO article (outlet_id, url, published_at, title, body, ingest_status) "
            "VALUES (?, ?, '2024-01-01', 'Title', 'Body', 'ok')",
            (outlet_id, "http://example.com/article1"),
        )
        conn.commit()

    conn.close()


def test_claim_certainty_check(tmp_path):
    """Test that certainty must be in [0,1]."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Setup: outlet, article, event
    cursor = conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('outlet1', 1)")
    outlet_id = cursor.lastrowid
    conn.execute(
        "INSERT INTO article (outlet_id, url, ingest_status) VALUES (?, ?, 'ok')",
        (outlet_id, "http://ex.com/1"),
    )
    article_id = cursor.lastrowid
    conn.execute(
        "INSERT INTO event (label) VALUES (?)", ("test event",)
    )
    event_id = cursor.lastrowid
    conn.commit()

    # Valid certainty
    conn.execute(
        "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
        "VALUES (?, ?, 0.5, 0.0, 0.9)",
        (article_id, event_id),
    )
    conn.commit()

    # Invalid certainty > 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
            "VALUES (?, ?, 1.5, 0.0, 0.9)",
            (article_id, event_id),
        )
        conn.commit()

    # Invalid certainty < 0
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
            "VALUES (?, ?, -0.1, 0.0, 0.9)",
            (article_id, event_id),
        )
        conn.commit()

    conn.close()


def test_claim_valence_check(tmp_path):
    """Test that valence must be in [-1,1]."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Setup
    cursor = conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('outlet1', 1)")
    outlet_id = cursor.lastrowid
    conn.execute(
        "INSERT INTO article (outlet_id, url, ingest_status) VALUES (?, ?, 'ok')",
        (outlet_id, "http://ex.com/1"),
    )
    article_id = cursor.lastrowid
    cursor = conn.execute("INSERT INTO event (label) VALUES (?)", ("test event",))
    event_id = cursor.lastrowid
    conn.commit()

    # Valid
    conn.execute(
        "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
        "VALUES (?, ?, 0.5, 0.5, 0.9)",
        (article_id, event_id),
    )
    conn.commit()

    # Invalid > 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
            "VALUES (?, ?, 0.5, 1.5, 0.9)",
            (article_id, event_id),
        )
        conn.commit()

    # Invalid < -1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO claim (article_id, event_id, certainty, valence, extraction_score) "
            "VALUES (?, ?, 0.5, -1.5, 0.9)",
            (article_id, event_id),
        )
        conn.commit()

    conn.close()


def test_recovery_report_verdict_check(tmp_path):
    """Test that recovery_report.verdict is constrained."""
    db_path = tmp_path / "test.db"
    conn = connect(str(db_path))

    # Setup
    conn.execute("INSERT INTO outlet (name, is_synthetic) VALUES ('outlet1', 1)")
    cursor = conn.execute("INSERT INTO corpus (seed, params_json, validation_status) VALUES (42, '{}', 'PASSED')")
    corpus_id = cursor.lastrowid
    conn.execute(
        "INSERT INTO inference_run (created_at, corpus_id, status) VALUES (?, ?, 'converged')",
        ("2024-01-01", corpus_id),
    )
    run_id = cursor.lastrowid
    conn.commit()

    # Valid verdict
    conn.execute(
        "INSERT INTO recovery_report (run_id, corpus_id, verdict) VALUES (?, ?, 'PASS')",
        (run_id, corpus_id),
    )
    conn.commit()

    # Invalid verdict
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO recovery_report (run_id, corpus_id, verdict) VALUES (?, ?, 'MAYBE')",
            (run_id, corpus_id),
        )
        conn.commit()

    conn.close()


LOOKUPS = {
    # us_headlines.load_us_headlines, once per corpus row
    "idx_article_url": "SELECT id FROM article WHERE url = ?",
    # framing.update_framing_for_article, once per article
    "idx_claim_article_id": "SELECT id, actor, action, object FROM claim WHERE article_id = ?",
    # gates.check_corroboration and consensus_distance, once per event
    "idx_claim_event_id": (
        "SELECT a.outlet_id FROM claim c JOIN article a ON c.article_id = a.id "
        "WHERE c.event_id = ?"
    ),
}


def _plans(conn):
    return {
        name: " | ".join(r[3] for r in conn.execute(f"EXPLAIN QUERY PLAN {sql}", ("x",)))
        for name, sql in LOOKUPS.items()
    }


def _assert_lookups_indexed(conn):
    for name, plan in _plans(conn).items():
        assert name in plan, plan
        assert "SCAN" not in plan, plan


def _old_db(path, last_version):
    """Database as an earlier release left it: migrations up to last_version."""
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT)"
    )
    migrations = Path(stapled.db.__file__).parent / "migrations"
    for f in sorted(migrations.glob("*.sql")):
        version = int(f.stem.split("_")[0])
        if version <= last_version:
            conn.executescript(f.read_text())
            conn.execute("INSERT INTO schema_migrations VALUES (?, 'then')", (version,))
    conn.commit()
    return conn


def test_point_lookups_use_indexes_on_fresh_db(tmp_path):
    """Per-row lookups must not scan the table (loading was quadratic)."""
    _assert_lookups_indexed(connect(str(tmp_path / "fresh.db")))


def test_index_migration_upgrades_existing_db_with_shared_urls(tmp_path):
    """An old DB may hold one url under two outlets; the upgrade keeps both rows."""
    path = tmp_path / "old.db"
    old = _old_db(path, last_version=6)
    old.execute("INSERT INTO outlet (id, name) VALUES (1, 'a'), (2, 'b')")
    old.execute(
        "INSERT INTO article (id, outlet_id, url) VALUES (1, 1, 'http://x/1'), (2, 2, 'http://x/1')"
    )
    old.execute("INSERT INTO claim (id, article_id) VALUES (1, 1), (2, 2)")
    old.commit()
    old.close()

    conn = connect(str(path))
    _assert_lookups_indexed(conn)
    rows = conn.execute("SELECT id FROM article WHERE url = 'http://x/1' ORDER BY id")
    assert [r[0] for r in rows] == [1, 2]
    applied = dict(conn.execute("SELECT version, applied_at FROM schema_migrations"))
    assert applied[6] == "then" and applied[7] != "then"


def test_migrations_are_repeatable(tmp_path):
    """Reopening applies nothing; replaying every script changes no schema object."""
    path = str(tmp_path / "again.db")
    conn = connect(path)
    schema = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    stamps = conn.execute("SELECT * FROM schema_migrations").fetchall()
    conn.close()

    conn = connect(path)
    assert conn.execute("SELECT * FROM schema_migrations").fetchall() == stamps

    # A crash after a script ran but before its version row was stored replays it.
    conn.execute("DELETE FROM schema_migrations")
    conn.commit()
    conn.close()
    conn = connect(path)
    assert (
        conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        == schema
    )
    assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == len(stamps)


def test_two_processes_may_open_a_database_that_needs_migrating(tmp_path):
    """The slower one failed with UNIQUE constraint failed: schema_migrations.version."""
    path = str(tmp_path / "shared.db")

    class Slower(sqlite3.Connection):
        """Another process opens the database after this one has seen what is missing."""

        def executescript(self, sql):
            connect(path).close()
            return super().executescript(sql)

    conn = sqlite3.connect(path, factory=Slower)
    _apply_migrations(conn)
    versions = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions == list(range(1, len(versions) + 1))
    assert len(versions) >= 7
