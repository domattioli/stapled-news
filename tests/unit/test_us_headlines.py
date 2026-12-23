"""Tests for US headlines CSV loader."""

import csv
import gzip
import tempfile
from pathlib import Path

import pytest

from stapled.db import connect
from stapled.ingest.dedup import dedup_articles
from stapled.ingest.us_headlines import load_us_headlines


@pytest.fixture
def tmp_db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        conn = connect(str(db_path))
        yield conn
        conn.close()


@pytest.fixture
def tmp_csv_dir():
    """Create a temporary directory for CSV files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


def test_load_basic(tmp_db, tmp_csv_dir):
    """Test basic load: 3 domains, one below floor (min_outlet_articles=2)."""
    csv_path = tmp_csv_dir / "headlines.csv"

    # Create CSV: domain,title,url,seendate,source
    rows = [
        {"domain": "bbc.com", "title": "Senate denies report on security", "url": "http://bbc.com/1", "seendate": "20260612T140000Z", "source": ""},
        {"domain": "bbc.com", "title": "Parliament approves new bill", "url": "http://bbc.com/2", "seendate": "20260612T150000Z", "source": ""},
        {"domain": "cnn.com", "title": "Breaking news today", "url": "http://cnn.com/1", "seendate": "20260612T160000Z", "source": ""},
        {"domain": "cnn.com", "title": "Another story", "url": "http://cnn.com/2", "seendate": "20260612T170000Z", "source": ""},
        {"domain": "nytimes.com", "title": "Only one from this outlet", "url": "http://nytimes.com/1", "seendate": "20260612T180000Z", "source": ""},
    ]

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["domain", "title", "url", "seendate", "source"])
        writer.writeheader()
        writer.writerows(rows)

    # Load with min_outlet_articles=2 → only bbc.com and cnn.com kept
    counts = load_us_headlines(tmp_db, path=str(csv_path), min_outlet_articles=2)

    # Assertions
    assert counts["rows_read"] == 5
    assert counts["articles_new"] == 4  # bbc.com (2) + cnn.com (2)
    assert counts["articles_existing"] == 0
    assert counts["outlets_kept"] == 2  # bbc.com, cnn.com
    assert counts["outlets_dropped"] == 1  # nytimes.com

    # Check that outlets were created
    cursor = tmp_db.execute("SELECT COUNT(*) FROM outlet WHERE name IN ('bbc.com', 'cnn.com')")
    assert cursor.fetchone()[0] == 2

    # Check that nytimes outlet was NOT created
    cursor = tmp_db.execute("SELECT COUNT(*) FROM outlet WHERE name = 'nytimes.com'")
    assert cursor.fetchone()[0] == 0

    # Check claims were created: "denies" should trigger not-occurred
    cursor = tmp_db.execute(
        "SELECT action FROM claim WHERE article_id IN (SELECT id FROM article WHERE title LIKE 'Senate denies%')"
    )
    row = cursor.fetchone()
    assert row is not None
    assert row[0] == "not-occurred"


def test_idempotent_rerun(tmp_db, tmp_csv_dir):
    """Test idempotent rerun: second load has no new articles."""
    csv_path = tmp_csv_dir / "headlines.csv"

    rows = [
        {"domain": "bbc.com", "title": "Story 1", "url": "http://bbc.com/1", "seendate": "20260612T140000Z", "source": ""},
        {"domain": "bbc.com", "title": "Story 2", "url": "http://bbc.com/2", "seendate": "20260612T150000Z", "source": ""},
    ]

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["domain", "title", "url", "seendate", "source"])
        writer.writeheader()
        writer.writerows(rows)

    # First load
    counts1 = load_us_headlines(tmp_db, path=str(csv_path), min_outlet_articles=1)
    assert counts1["articles_new"] == 2
    assert counts1["articles_existing"] == 0

    # Second load (same CSV)
    counts2 = load_us_headlines(tmp_db, path=str(csv_path), min_outlet_articles=1)
    assert counts2["articles_new"] == 0
    assert counts2["articles_existing"] == 2

    # Verify no duplicate articles in DB
    cursor = tmp_db.execute("SELECT COUNT(*) FROM article")
    assert cursor.fetchone()[0] == 2


def test_gz_and_plain(tmp_db, tmp_csv_dir):
    """Test both .gz and plain CSV paths work."""
    csv_path = tmp_csv_dir / "headlines.csv"
    gz_path = tmp_csv_dir / "headlines.csv.gz"

    rows = [
        {"domain": "bbc.com", "title": "Story 1", "url": "http://bbc.com/1", "seendate": "20260612T140000Z", "source": ""},
        {"domain": "bbc.com", "title": "Story 2", "url": "http://bbc.com/2", "seendate": "20260612T150000Z", "source": ""},
    ]

    # Create plain CSV
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["domain", "title", "url", "seendate", "source"])
        writer.writeheader()
        writer.writerows(rows)

    # Create gzipped CSV
    with gzip.open(gz_path, "wt", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["domain", "title", "url", "seendate", "source"])
        writer.writeheader()
        writer.writerows(rows)

    # Load plain
    counts_plain = load_us_headlines(tmp_db, path=str(csv_path), min_outlet_articles=1)
    assert counts_plain["articles_new"] == 2

    # Load gzipped (will be existing)
    counts_gz = load_us_headlines(tmp_db, path=str(gz_path), min_outlet_articles=1)
    assert counts_gz["articles_new"] == 0
    assert counts_gz["articles_existing"] == 2


def test_url_platform_skip(tmp_db, tmp_csv_dir):
    """Test that youtube.com URLs are skipped."""
    csv_path = tmp_csv_dir / "headlines.csv"

    rows = [
        {"domain": "", "title": "Video story", "url": "https://www.youtube.com/watch?v=abc123", "seendate": "20260612T140000Z", "source": ""},
        {"domain": "bbc.com", "title": "Real story", "url": "http://bbc.com/1", "seendate": "20260612T150000Z", "source": ""},
    ]

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["domain", "title", "url", "seendate", "source"])
        writer.writeheader()
        writer.writerows(rows)

    # Load with min_outlet_articles=1
    counts = load_us_headlines(tmp_db, path=str(csv_path), min_outlet_articles=1)

    # Only bbc.com article should load (youtube skipped)
    assert counts["rows_read"] == 2
    assert counts["articles_new"] == 1  # only bbc.com
    assert counts["skipped"] >= 1  # youtube skipped

    # Verify no youtube outlet
    cursor = tmp_db.execute("SELECT COUNT(*) FROM outlet WHERE name LIKE '%youtube%'")
    assert cursor.fetchone()[0] == 0


def _load_titles(conn, tmp_path, titles):
    path = tmp_path / "titles.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["domain", "title", "url", "seendate", "source"])
        for i, title in enumerate(titles):
            writer.writerow(["a.com", title, f"http://a.com/{i}", "20260612T140000Z", "rss"])
    load_us_headlines(conn, path=str(path), min_outlet_articles=1)
    return conn.execute(
        "SELECT a.title, a.body, c.action FROM article a JOIN claim c ON c.article_id = a.id"
        " ORDER BY a.id"
    ).fetchall()


def test_feed_markup_is_not_part_of_the_headline(tmp_db, tmp_path):
    """11% of the corpus rows hold entities, so copies of a story did not match."""
    raw = [
        "Trump&#8217;s budget &amp; tax plan passes the Senate",
        "Trump\u2019s budget & tax plan passes the Senate",
        "&lt;em&gt;Dobbs&lt;/em&gt; at  Four",
        "Approval below &lt;40%, poll says",
        "Unclosed &lt;img src=x onerror=alert(1) ",
    ]
    rows = _load_titles(tmp_db, tmp_path, raw)
    assert [r["title"] for r in rows] == [
        raw[1], raw[1], "Dobbs at Four", "Approval below <40%, poll says", "Unclosed",
    ]
    assert all(r["title"] == r["body"] for r in rows)
    assert dedup_articles(tmp_db) == 1


def test_negation_does_not_depend_on_the_apostrophe(tmp_db, tmp_path):
    """Most outlets print the typographic apostrophe; it was read as an assertion."""
    rows = _load_titles(tmp_db, tmp_path, [
        "Senator won't seek reelection",
        "Senator won\u2019t seek reelection",
        "Senator won&#8217;t seek reelection",
        "Senator won the election",
    ])
    assert [r["action"] for r in rows] == ["not-occurred"] * 3 + ["occurred"]


def test_older_snapshot_does_not_move_last_seen_back(tmp_db, tmp_path):
    def load(seendate):
        path = tmp_path / "one.csv"
        path.write_text(
            f"domain,title,url,seendate,source\na.com,Senate votes,http://a.com/1,{seendate},rss\n"
        )
        load_us_headlines(tmp_db, path=str(path), min_outlet_articles=1)
        return tuple(tmp_db.execute("SELECT first_seen, last_seen FROM fp_article_meta").fetchone())

    load("20260612T140000Z")
    assert load("20260614T140000Z") == ("2026-06-12T14:00:00Z", "2026-06-14T14:00:00Z")
    assert load("20260612T140000Z") == ("2026-06-12T14:00:00Z", "2026-06-14T14:00:00Z")
