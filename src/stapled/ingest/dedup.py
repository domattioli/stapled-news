"""Near-duplicate detection via SimHash clustering."""

import hashlib
import re
import sqlite3
from collections.abc import Iterable

# Articles whose 64-bit SimHashes differ in at most this many bits are copies.
MAX_HAMMING = 6


class UnionFind:
    """Union-find data structure for clustering."""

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


def dedup_articles(conn: sqlite3.Connection) -> int:
    """
    Near-duplicate detection via SimHash.

    Compares every article without a dedup_cluster_id against all articles, so a
    re-ingested copy joins the cluster its story already has. Safe to re-run.
    Returns number of dedup clusters created (size >= 2).
    """
    articles = conn.execute(
        "SELECT id, body, dedup_cluster_id FROM article ORDER BY id"
    ).fetchall()
    cluster_of = {row[0]: row[2] for row in articles}
    if None not in cluster_of.values():
        return 0

    hashes = {row[0]: _simhash(row[1]) for row in articles}

    # Banded bucketing: partition hash space into 4 bands of 16 bits
    # For each band, articles with same bucket are candidates
    buckets: dict[tuple[int, str], list[int]] = {}
    for article_id, h in hashes.items():
        for band in range(4):
            buckets.setdefault((band, _get_band_bits(h, band)), []).append(article_id)

    pairs = (
        (members[i], members[j])
        for members in buckets.values()
        for i in range(len(members))
        for j in range(i + 1, len(members))
    )
    return _join_clusters(conn, cluster_of, hashes, pairs)


def _join_clusters(
    conn: sqlite3.Connection,
    cluster_of: dict[int, int | None],
    hashes: dict[int, int],
    pairs: Iterable[tuple[int, int]],
) -> int:
    """
    Store the clusters implied by candidate pairs with Hamming distance <= 6.

    A cluster that already exists takes part as one node, so new articles that
    bridge several clusters merge all of them at once. The merged cluster keeps
    the lowest existing id; new ids start above every id in use. Pairs in which
    both articles already have a cluster are left alone.
    Returns number of clusters created.
    """

    def node(article_id: int) -> tuple[str, int]:
        cluster_id = cluster_of[article_id]
        return ("article", article_id) if cluster_id is None else ("cluster", cluster_id)

    index: dict[tuple[str, int], int] = {}
    for article_id in cluster_of:
        index.setdefault(node(article_id), len(index))

    uf = UnionFind(len(index))
    for a, b in pairs:
        if cluster_of[a] is not None and cluster_of[b] is not None:
            continue
        if _hamming_distance(hashes[a], hashes[b]) <= MAX_HAMMING:
            uf.union(index[node(a)], index[node(b)])

    groups: dict[int, list[tuple[str, int]]] = {}
    for key, i in index.items():
        groups.setdefault(uf.find(i), []).append(key)

    max_id = conn.execute(
        "SELECT COALESCE(MAX(dedup_cluster_id), 0) FROM article"
    ).fetchone()[0]
    created = 0
    for group_idx, members in enumerate(groups.values()):
        if len(members) < 2:
            continue
        existing = sorted(i for kind, i in members if kind == "cluster")
        if existing:
            target = existing[0]
        else:
            target = max_id + group_idx + 1
            created += 1
        conn.executemany(
            "UPDATE article SET dedup_cluster_id = ? WHERE dedup_cluster_id = ?",
            [(target, other) for other in existing[1:]],
        )
        conn.executemany(
            "UPDATE article SET dedup_cluster_id = ? WHERE id = ?",
            [(target, i) for kind, i in members if kind == "article"],
        )

    conn.commit()
    return created


def _simhash(text: str) -> int:
    """Compute 64-bit SimHash from text via 5-word shingles."""
    text = _normalize_text(text)
    words = text.split()

    if len(words) < 5:
        # Too short; fall back to hash of full text
        return int(hashlib.sha256(text.encode()).hexdigest(), 16) & ((1 << 64) - 1)

    # Extract 5-word shingles
    shingles = []
    for i in range(len(words) - 4):
        shingle = " ".join(words[i : i + 5])
        shingles.append(shingle)

    # Hash each shingle and accumulate bit vector
    bit_vector = [0] * 64
    for shingle in shingles:
        h = int(hashlib.md5(shingle.encode()).hexdigest(), 16)
        for bit_idx in range(64):
            if (h >> bit_idx) & 1:
                bit_vector[bit_idx] += 1

    # Threshold: if bit appears in > half the shingles, set it
    threshold = len(shingles) / 2
    result = 0
    for i in range(64):
        if bit_vector[i] > threshold:
            result |= 1 << i

    return result


def _normalize_text(text: str) -> str:
    """Lowercase, remove punctuation, collapse whitespace."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)  # Remove non-word chars
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _get_band_bits(h: int, band: int) -> str:
    """Extract 16-bit band from 64-bit hash as hex string."""
    # Band 0: bits 0-15, Band 1: bits 16-31, etc.
    start = band * 16
    mask = (1 << 16) - 1
    bits = (h >> start) & mask
    return format(bits, "04x")


def _hamming_distance(h1: int, h2: int) -> int:
    """Hamming distance between two 64-bit integers."""
    xor = h1 ^ h2
    return xor.bit_count()
