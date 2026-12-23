"""Incremental claim alignment with frozen TF-IDF vocab."""

import json
import sqlite3

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

# Claims compared with all events at once
BLOCK_SIZE = 256


class UnionFind:
    """Union-find for clustering."""

    def __init__(self, n: int):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])
        return self.parent[x]

    def union(self, x: int, y: int) -> None:
        px, py = self.find(x), self.find(y)
        if px == py:
            return
        if self.rank[px] < self.rank[py]:
            px, py = py, px
        self.parent[py] = px
        if self.rank[px] == self.rank[py]:
            self.rank[px] += 1


def align_incremental(
    conn: sqlite3.Connection,
    claim_ids: list[int],
    similarity_threshold: float = 0.55,
) -> dict[str, int]:
    """
    Align new claims into events, using frozen TF-IDF vocab if available.
    Batch 1: freeze vocab in tfidf_vocab table.
    Every batch: in order of claim id, a claim joins the event whose claims have the
    highest mean cosine with it, if that is >= threshold, else it starts a new event.
    Events started earlier in the same batch count too.

    Returns:
        {events_created, claims_aligned, claims_unaligned}
    """
    # Load new claims
    cursor = conn.execute(
        """
        SELECT c.id, c.actor, c.action, c.object, a.title, a.outlet_id
        FROM claim c
        JOIN article a ON c.article_id = a.id
        WHERE c.id IN (SELECT value FROM json_each(?)) AND c.event_id IS NULL
        ORDER BY c.id
        """,
        (json.dumps(claim_ids),),
    )
    claim_rows = cursor.fetchall()

    if not claim_rows:
        return {"events_created": 0, "claims_aligned": 0, "claims_unaligned": 0}

    new_claim_ids = [row[0] for row in claim_rows]
    claim_texts = [_normalize_claim_text(row[1], row[2], row[3], row[4]) for row in claim_rows]

    # Check if vocab is frozen
    vocab_cursor = conn.execute("SELECT COUNT(*) FROM tfidf_vocab")
    vocab_frozen = vocab_cursor.fetchone()[0] > 0

    if vocab_frozen:
        # Vectorize new claims using frozen vocab
        vocab_rows = conn.execute("SELECT term, idx, idf FROM tfidf_vocab ORDER BY idx").fetchall()
        tfidf = _vectorizer(vocabulary={row[0]: row[1] for row in vocab_rows})
        tfidf.idf_ = np.array([row[2] for row in vocab_rows])
        vectors = tfidf.transform(claim_texts)
    else:
        # First batch: fit vocab
        tfidf = _vectorizer(max_features=5000)
        vectors = tfidf.fit_transform(claim_texts)

        # Store vocab (convert numpy int64 to Python int)
        for term, idx in tfidf.vocabulary_.items():
            idf = float(tfidf.idf_[idx])
            conn.execute(
                "INSERT INTO tfidf_vocab (term, idx, idf) VALUES (?, ?, ?)",
                (term, int(idx), idf),
            )

    # Load existing centroids, as the sum of the claim vectors of each event
    centroid_rows = conn.execute(
        "SELECT event_id, vec_json, n FROM event_centroid ORDER BY event_id"
    ).fetchall()
    event_ids = [row[0] for row in centroid_rows]
    counts = [row[2] for row in centroid_rows]
    sums = _load_centroid_sums([row[1] for row in centroid_rows], counts, vectors.shape[1])

    event_of, sums, counts = _join_events(vectors, sums, counts, similarity_threshold)

    # Assign claims to events
    events_created = len(counts) - len(event_ids)
    event_ids += [_create_event(conn) for _ in range(events_created)]
    conn.executemany(
        "UPDATE claim SET event_id = ? WHERE id = ?",
        [(event_ids[e], claim_id) for e, claim_id in zip(event_of, new_claim_ids)],
    )

    # Store the centroids that changed
    for e in sorted(set(event_of)):
        row = sums[[e]]
        vec = {int(idx): total / counts[e] for idx, total in zip(row.indices, row.data.tolist())}
        conn.execute(
            """INSERT INTO event_centroid (event_id, vec_json, n) VALUES (?, ?, ?)
               ON CONFLICT(event_id) DO UPDATE SET vec_json = excluded.vec_json, n = excluded.n""",
            (event_ids[e], json.dumps(vec), counts[e]),
        )

    conn.commit()

    # Count aligned vs unaligned
    claims_aligned = len(new_claim_ids)
    claims_unaligned = len(claim_ids) - claims_aligned

    return {
        "events_created": events_created,
        "claims_aligned": claims_aligned,
        "claims_unaligned": claims_unaligned,
    }


def _normalize_claim_text(actor: str, action: str, obj: str, title: str) -> str:
    """Normalize claim to text for vectorization."""
    parts = []
    if actor:
        parts.append(actor.lower())
    if action:
        parts.append(action.lower())
    if obj:
        parts.append(obj.lower())
    if title:
        parts.append(title.lower())
    return " ".join(parts)


def _vectorizer(**kwargs) -> TfidfVectorizer:
    """
    Vectorizer for claim texts. Fitting the vocab and applying the frozen one must
    split text the same way, so both build it here.
    """
    return TfidfVectorizer(stop_words="english", ngram_range=(1, 2), **kwargs)


def _load_centroid_sums(stored: list[str], counts: list[int], n_terms: int) -> sparse.csr_matrix:
    """
    Stored centroids times their claim counts, one row per event. A centroid is stored
    as {term idx: weight}, in older databases as a dense list.
    """
    rows, cols, weights = [], [], []
    for i, (vec_json, count) in enumerate(zip(stored, counts)):
        vec = json.loads(vec_json)
        for idx, weight in vec.items() if isinstance(vec, dict) else enumerate(vec):
            if weight:
                rows.append(i)
                cols.append(int(idx))
                weights.append(weight * count)
    return sparse.csr_matrix((weights, (rows, cols)), shape=(len(stored), n_terms))


def _join_events(
    vectors: sparse.csr_matrix, sums: sparse.csr_matrix, counts: list[int], threshold: float
) -> tuple[list[int], sparse.csr_matrix, list[int]]:
    """
    Give each claim, in row order, the row number of its event in sums.

    vectors are unit vectors, so claim @ sum / count is the mean cosine with the claims
    of an event. It keeps a chain of pairwise similar claims from growing into one event.

    Returns:
        (event row per claim, sums and counts with the claims added and new events
        appended)
    """
    counts = list(counts)
    event_of = []
    # Blocks bound the dense arrays: block x events, not claims x claims
    for start in range(0, vectors.shape[0], BLOCK_SIZE):
        block = vectors[start : start + BLOCK_SIZE]
        size = block.shape[0]
        between = (block @ block.T).toarray()
        dots = np.hstack([(block @ sums.T).toarray(), np.zeros((size, size))])
        n = np.array(counts + [0] * size, dtype=float)
        n_events = len(counts)
        joined = []
        for i in range(size):
            mean_cosine = dots[i, :n_events] / n[:n_events]
            e = int(np.argmax(mean_cosine)) if n_events else 0
            if n_events == 0 or mean_cosine[e] < threshold:
                e = n_events
                n_events += 1
            n[e] += 1
            dots[i + 1 :, e] += between[i + 1 :, i]
            joined.append(e)
        counts = [int(k) for k in n[:n_events]]
        member = sparse.csr_matrix((np.ones(size), (joined, range(size))), shape=(n_events, size))
        sums.resize(n_events, sums.shape[1])
        sums = (sums + member @ block).tocsr()
        event_of += joined
    return event_of, sums, counts


def _create_event(conn: sqlite3.Connection) -> int:
    """Create new event, return event_id."""
    cursor = conn.execute(
        "INSERT INTO event (corpus_id, label, true_state) VALUES (NULL, NULL, NULL)"
    )
    return cursor.lastrowid
