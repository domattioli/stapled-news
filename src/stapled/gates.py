"""Stage-gate enforcement for the inference pipeline."""

import sqlite3


class GateError(Exception):
    """Raised when a stage gate is not passed."""



def assert_corpus_passed(conn: sqlite3.Connection, corpus_id: int) -> None:
    """Raise GateError unless corpus validation_status='PASSED'."""
    cursor = conn.execute(
        "SELECT validation_status FROM corpus WHERE id = ?", (corpus_id,)
    )
    row = cursor.fetchone()
    if not row:
        raise GateError(f"Corpus {corpus_id} not found")
    status = row[0]
    if status != "PASSED":
        raise GateError(
            f"Corpus {corpus_id} validation status is '{status}', not 'PASSED'. "
            f"Run 'stapled synth validate --corpus {corpus_id}' first."
        )


def assert_recovery_passed(conn: sqlite3.Connection) -> None:
    """Raise GateError unless there exists a recovery_report with verdict='PASS'."""
    cursor = conn.execute(
        "SELECT id FROM recovery_report WHERE verdict = 'PASS' LIMIT 1"
    )
    row = cursor.fetchone()
    if not row:
        raise GateError(
            "No passing recovery report found. "
            "Run synthetic corpus inference and scoring first."
        )


def corroboration_label(conn: sqlite3.Connection, event_id: int) -> str:
    """
    Return 'triangulated' if two different outlets support the event with two
    different accounts, else 'uncorroborated'.

    An account is a syndication cluster (one vote however many outlets carry it)
    or an article outside any cluster. At least 2 outlets and at least 2 accounts
    is the exact condition: if no two outlets could be paired with two different
    accounts, every claim would share one outlet or one account.
    """
    cursor = conn.execute(
        """
        SELECT COUNT(DISTINCT a.outlet_id),
               COUNT(DISTINCT CASE WHEN a.dedup_cluster_id IS NOT NULL
                                   THEN 'c' || a.dedup_cluster_id
                                   ELSE 'a' || a.id END)
        FROM claim c
        JOIN article a ON c.article_id = a.id
        WHERE c.event_id = ?
    """,
        (event_id,),
    )
    outlets, accounts = cursor.fetchone()
    return "triangulated" if outlets >= 2 and accounts >= 2 else "uncorroborated"
