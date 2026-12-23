"""Framing metadata extraction: hedging, certainty, valence, attribution."""

import json
import re
import sqlite3

# Hedging lexicon
STRONG_HEDGE = ["might", "could", "may", "appears", "seems"]
WEAK_HEDGE = ["allegedly", "reportedly", "claims"]
ATTRIBUTION_PHRASES = {
    "official": ["officials said", "spokesman", "statement", "confirmed"],
    "anonymous-source": ["sources said", "aides said", "according to sources"],
    "secondhand": ["according to", "per", "via"],
}

# Sentiment words
POSITIVE_WORDS = [
    "won", "victory", "triumph", "success", "approved", "supported",
    "passed", "agreed", "thriving", "growing", "improving",
]
NEGATIVE_WORDS = [
    "lost", "defeat", "failure", "rejected", "opposed", "killed",
    "arrested", "died", "attacked", "declining", "falling",
]


def update_framing_for_article(
    conn: sqlite3.Connection,
    article_id: int,
    body: str,
) -> dict[str, int]:
    """
    Update framing metadata (hedging, certainty, valence, attribution)
    for all claims from an article. Returns {claims_updated: int}.
    """
    cursor = conn.execute(
        "SELECT id, actor, action, object FROM claim WHERE article_id = ?",
        (article_id,),
    )
    claims = cursor.fetchall()

    count = 0
    for claim_id, actor, action, obj in claims:
        if not action:
            continue

        # Build claim text for analysis
        claim_text = f"{actor or ''} {action} {obj or ''}".strip()

        # Extract framing
        hedging, certainty = _extract_hedging_certainty(body, claim_text)
        valence = _extract_valence(claim_text)
        attribution = _extract_attribution(body, claim_text)

        # Update claim
        conn.execute(
            """UPDATE claim
               SET hedging = ?, certainty = ?, valence = ?, attribution = ?
               WHERE id = ?""",
            (hedging, certainty, valence, attribution, claim_id),
        )
        count += 1

    conn.commit()
    return {"claims_updated": count}


def update_all_framing(
    conn: sqlite3.Connection, article_ids: list[int] | None = None
) -> dict[str, int]:
    """
    Frame real-corpus claims that have no framing yet, optionally only those of
    article_ids. Synthetic claims are skipped: their certainty and valence are seeded.

    Unframed means as inserted: loaders leave attribution NULL, claim extraction
    writes hedging 'none' with certainty 0.5. Framing never produces either, since
    it always sets attribution and gives unhedged claims certainty 1.0.
    """
    in_batch = "" if article_ids is None else "AND a.id IN (SELECT value FROM json_each(?))"
    cursor = conn.execute(
        f"""
        SELECT DISTINCT a.id, a.body
        FROM article a
        JOIN claim c ON a.id = c.article_id
        WHERE a.corpus_id IS NULL
        AND (c.attribution IS NULL OR (c.hedging = 'none' AND c.certainty = 0.5))
        {in_batch}
        ORDER BY a.id
    """,
        () if article_ids is None else (json.dumps(article_ids),),
    )

    total = {"claims_updated": 0}
    for article_id, body in cursor.fetchall():
        counts = update_framing_for_article(conn, article_id, body)
        total["claims_updated"] += counts["claims_updated"]

    return total


def _extract_hedging_certainty(
    text: str, claim_text: str
) -> tuple[str, float]:
    """
    Determine hedging level (none/weak/strong) and certainty [0.05, 1.0].
    Certainty: 1.0 - 0.25*weak_hits - 0.5*strong_hits, clipped to [0.05, 1.0].
    """
    claim_lower = claim_text.lower()

    strong_hits = sum(
        1 for h in STRONG_HEDGE if re.search(r"\b" + h + r"\b", claim_lower)
    )
    weak_hits = sum(
        1 for h in WEAK_HEDGE if re.search(r"\b" + h + r"\b", claim_lower)
    )

    # Determine hedging level
    if strong_hits > 0:
        hedging = "strong"
    elif weak_hits > 0:
        hedging = "weak"
    else:
        hedging = "none"

    # Compute certainty
    certainty = 1.0 - 0.25 * weak_hits - 0.5 * strong_hits
    certainty = max(0.05, min(1.0, certainty))

    return hedging, certainty


def _extract_valence(claim_text: str) -> float:
    """
    Extract valence from claim text: mean of positive/negative word occurrences.
    Returns float in [-1, 1].
    """
    claim_lower = claim_text.lower()

    positive_count = sum(
        1 for w in POSITIVE_WORDS if re.search(r"\b" + w + r"\b", claim_lower)
    )
    negative_count = sum(
        1 for w in NEGATIVE_WORDS if re.search(r"\b" + w + r"\b", claim_lower)
    )

    if positive_count + negative_count == 0:
        return 0.0

    valence = (positive_count - negative_count) / (positive_count + negative_count)
    return max(-1.0, min(1.0, valence))


def _extract_attribution(text: str, claim_text: str) -> str:
    """
    Determine attribution type: 'direct', 'official', 'anonymous-source', 'secondhand'.
    """
    text_lower = text.lower()

    # Check official
    for phrase in ATTRIBUTION_PHRASES["official"]:
        if re.search(r"\b" + phrase + r"\b", text_lower):
            return "official"

    # Check anonymous-source
    for phrase in ATTRIBUTION_PHRASES["anonymous-source"]:
        if re.search(r"\b" + phrase + r"\b", text_lower):
            return "anonymous-source"

    # Check secondhand
    for phrase in ATTRIBUTION_PHRASES["secondhand"]:
        if re.search(r"\b" + phrase + r"\b", text_lower):
            return "secondhand"

    return "direct"
