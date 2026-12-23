"""Streaming remote CSV ingestion with cursor resumption."""

import csv
import io
import sqlite3
import urllib.error
import urllib.request
from collections.abc import Generator
from datetime import UTC, datetime


def iter_remote_lines(
    url: str, batch_bytes: int, conn: sqlite3.Connection,
    malformed_threshold: float = 0.01,
    delimiter: str = ",",
    fieldnames: list[str] | None = None,
    quoting: bool = True,
) -> Generator[list[dict[str, str]], None, None]:
    """
    Resume from source_cursor using etag + Range header (HTTP 206).
    Yield lists of CSV rows (dicts), batch_bytes ≈ bytes yielded before yield.
    Record splitting: if quoting=True, split on newlines OUTSIDE quotes (RFC 4180).
    If quoting=False, split on plain newlines (no quote logic).
    On completion, set done=1 in source_cursor. If the connection drops, yield the
    complete records, keep the cursor after the last one and raise ConnectionError.

    Args:
        url: Remote CSV URL
        batch_bytes: Target batch size in bytes
        conn: Database connection
        delimiter: Field delimiter (default ',')
        fieldnames: Pre-defined field names. If provided, skip header parsing.
        quoting: If True, use RFC 4180 quote-aware splitting. If False, use plain newline split.

    Yields:
        Lists of CSV row dicts
    """
    # Load or create cursor
    cursor = conn.execute(
        "SELECT id, byte_offset, etag, rows_ingested, done FROM source_cursor WHERE source_url = ?",
        (url,),
    )
    row = cursor.fetchone()

    if row:
        cursor_id, byte_offset, etag, rows_ingested, done = row
        if done:
            return  # Already fully ingested
    else:
        cursor_id = _init_cursor(conn, url)
        byte_offset = 0
        etag = None
        rows_ingested = 0

    stored = conn.execute(
        "SELECT rows_malformed FROM source_malformed WHERE cursor_id = ?", (cursor_id,)
    ).fetchone()
    malformed_count = stored[0] if stored else 0

    headers = fieldnames if fieldnames else None

    # On resume (byte_offset > 0), fetch header from byte 0 to initialize headers
    if byte_offset > 0 and fieldnames is None:
        headers = _fetch_header(url, delimiter)

    response, start = _open_at(url, byte_offset, etag)
    if response is None:
        _check_malformed(malformed_count, rows_ingested, malformed_threshold)
        _mark_done(conn, cursor_id)
        return
    if start != byte_offset:
        # The file changed since the last run, so the offset means nothing in the
        # new version. Rows of the old version stay in the consumer's tables;
        # rows in both versions are yielded again and must be keyed by URL.
        byte_offset = 0
        rows_ingested = 0
        malformed_count = 0
        headers = fieldnames if fieldnames else None
        _update_cursor(conn, cursor_id, 0, None, 0, 0)
    elif byte_offset > 0 and headers is None:
        response.close()
        raise RuntimeError(f"cannot resume {url} at byte {byte_offset}: no header at byte 0")

    with response:
        # Get etag from headers
        new_etag = response.headers.get("ETag")
        total_size = _total_size(response.headers, byte_offset)

        # Read response in chunks, using quote-aware record splitting
        buffer = ""
        batch_rows = []
        batch_byte_count = 0
        consumed_bytes = 0  # Track exact file bytes consumed from all complete records
        received = byte_offset  # File position reached, complete record or not

        for chunk in iter(lambda: response.read(8192), b""):
            received += len(chunk)
            # Latin-1 maps each byte to one character: a chunk may end inside
            # a UTF-8 character, and len() keeps counting bytes of the file.
            buffer += chunk.decode("latin-1")

            # Split records: quoted (RFC 4180) or plain newline split
            if quoting:
                records = _split_quoted_records(buffer, delimiter)
            else:
                records = _split_plain_records(buffer)
            buffer = records[-1]  # Last element is incomplete record
            complete_records = records[:-1]

            for raw_record in complete_records:
                record_bytes = len(raw_record) + 1  # +1 for newline
                record_text = _decode_record(raw_record)

                if not record_text.strip("\r"):
                    consumed_bytes += record_bytes
                    continue  # blank line, not a record

                # First record is header (unless fieldnames or a resume supplied it)
                if headers is None:
                    headers = _parse_header(record_text, delimiter)
                    consumed_bytes += record_bytes
                    continue

                # Parse data row
                try:
                    if quoting:
                        reader = csv.reader(io.StringIO(record_text), delimiter=delimiter)
                        row = next(reader)
                        values = [v.strip() for v in row]
                    else:
                        # Plain split: no quote logic
                        values = [v.strip() for v in record_text.split(delimiter)]
                    if len(values) == len(headers):
                        row_dict = dict(zip(headers, values))
                        batch_rows.append(row_dict)
                        batch_byte_count += record_bytes
                        rows_ingested += 1
                    else:
                        malformed_count += 1
                except Exception:  # noqa: BLE001 - tolerate malformed records
                    malformed_count += 1

                consumed_bytes += record_bytes

                # Yield batch if size exceeded
                if batch_byte_count >= batch_bytes and batch_rows:
                    yield batch_rows
                    byte_offset += consumed_bytes
                    _update_cursor(
                        conn, cursor_id, byte_offset, new_etag, rows_ingested, malformed_count
                    )
                    batch_rows = []
                    batch_byte_count = 0
                    consumed_bytes = 0

        # read() reports a dropped connection as a normal end of data. The rest
        # of the buffer is then part of a record and is read again on resume.
        is_complete = total_size is None or received >= total_size
        if not is_complete:
            buffer = ""

        # Handle final incomplete record (file without trailing newline)
        if buffer:
            consumed_bytes += len(buffer)
            buffer = _decode_record(buffer)
        if buffer.strip() and headers is not None:
            try:
                if quoting:
                    reader = csv.reader(io.StringIO(buffer), delimiter=delimiter)
                    row = next(reader)
                    values = [v.strip() for v in row]
                else:
                    # Plain split: no quote logic
                    values = [v.strip() for v in buffer.split(delimiter)]
                if len(values) == len(headers):
                    row_dict = dict(zip(headers, values))
                    batch_rows.append(row_dict)
                    rows_ingested += 1
                else:
                    malformed_count += 1
            except Exception:  # noqa: BLE001 - tolerate malformed records and header sniffing failures
                malformed_count += 1

        # Check malformed rate before the cursor passes the last records, so that
        # the next run reports the same failure instead of an empty success
        _check_malformed(malformed_count, rows_ingested, malformed_threshold)

        # Yield remaining batch; always advance cursor past consumed tail bytes
        if batch_rows:
            yield batch_rows
        if consumed_bytes:
            byte_offset += consumed_bytes
            _update_cursor(
                conn, cursor_id, byte_offset, new_etag, rows_ingested, malformed_count
            )

        # Mark as done only if we've read all bytes
        if not is_complete:
            raise ConnectionError(
                f"{url} ended at byte {received} of {total_size}; run again to resume"
            )
        _mark_done(conn, cursor_id)


def _check_malformed(malformed: int, valid: int, threshold: float) -> None:
    """Raise if too many records of the file so far, earlier runs included, are malformed."""
    total = malformed + valid
    if total and malformed / total > threshold:
        raise RuntimeError(
            f"Malformed record rate {malformed / total:.2%} exceeds {threshold:.0%} threshold "
            f"({malformed} malformed of {total} total records)"
        )


def _fetch_header(url: str, delimiter: str) -> list[str] | None:
    """Column names from the first record of url. None if there are none."""
    req = urllib.request.Request(url)
    req.add_header("Range", "bytes=0-4095")
    try:
        with urllib.request.urlopen(req) as response:
            chunk = response.read(4096)
    except urllib.error.HTTPError as e:
        if e.code == 416:  # the file is empty now
            return None
        raise
    for record in _split_quoted_records(chunk.decode("latin-1"), delimiter):
        if record.strip("\r"):
            return _parse_header(_decode_record(record), delimiter)
    return None


def _parse_header(record_text: str, delimiter: str) -> list[str]:
    """Column names, without the byte order mark some exports start with."""
    reader = csv.reader(io.StringIO(record_text.removeprefix("\ufeff")), delimiter=delimiter)
    return [h.strip() for h in next(reader)]


def _open_at(url: str, byte_offset: int, etag: str | None):
    """
    Open url so that the next byte read is byte_offset of the file etag names.

    Returns (response, byte_offset). If the file is another version by now,
    returns (response, 0) for the whole new file. If nothing is left to read,
    returns (None, byte_offset).
    """
    if byte_offset == 0:
        return urllib.request.urlopen(urllib.request.Request(url)), 0

    req = urllib.request.Request(url)
    req.add_header("Range", f"bytes={byte_offset}-")
    if etag and etag.startswith('"'):
        # Only a strong ETag may be sent here. With a weak one the server must
        # ignore Range, so every resume would look like a changed file.
        req.add_header("If-Range", etag)

    try:
        response = urllib.request.urlopen(req)
    except urllib.error.HTTPError as e:
        if e.code != 416:
            raise
        # Range not satisfiable: fully read, or a shorter file than before
        e.close()
        size = _total_size(e.headers, 0) if e.headers.get("Content-Range") else byte_offset
        if size == byte_offset and not _etag_differs(etag, e.headers.get("ETag")):
            return None, byte_offset
        return urllib.request.urlopen(urllib.request.Request(url)), 0

    changed = _etag_differs(etag, response.headers.get("ETag"))
    if response.headers.get("Content-Range"):
        if not changed:
            return response, byte_offset
        response.close()  # part of the new file; the start is needed as well
        return urllib.request.urlopen(urllib.request.Request(url)), 0

    # The whole file: it changed, or the server does not support Range.
    if changed:
        return response, 0
    remaining = byte_offset
    while remaining:
        skipped = response.read(min(8192, remaining))
        if not skipped:
            return urllib.request.urlopen(urllib.request.Request(url)), 0
        remaining -= len(skipped)
    return response, byte_offset


def _etag_differs(old: str | None, new: str | None) -> bool:
    """Weak comparison (RFC 9110 8.8.3.2). A missing ETag proves no change."""
    if not old or not new:
        return False
    return old.removeprefix("W/").strip('"') != new.removeprefix("W/").strip('"')


def _total_size(headers, byte_offset: int) -> int | None:
    """Size of the whole file, from Content-Range or Content-Length."""
    content_range = headers.get("Content-Range")
    length = headers.get("Content-Length")
    try:
        if content_range:
            # Format: "bytes START-END/TOTAL", TOTAL may be "*"
            total = content_range.rsplit("/", 1)[-1]
            return int(total) if total != "*" else byte_offset + int(length)
        return int(length)
    except (TypeError, ValueError):
        return None


def _decode_record(raw: str) -> str:
    """Decode a complete record that is held as one character per byte."""
    return raw.encode("latin-1").decode("utf-8", errors="replace")


def _split_quoted_records(text: str, delimiter: str = ",") -> list[str]:
    """
    Split CSV text on newlines that fall OUTSIDE quotes (RFC 4180).
    As in the csv module, a quote opens a quoted field only at the start of the
    field. Elsewhere it is an ordinary character (5" pipe) and must not hide the
    newlines after it. Inside quotes, '""' is an escaped quote.

    Returns list where last element is the incomplete trailing record.
    """
    records = []
    current = ""
    in_quotes = False
    i = 0

    while i < len(text):
        char = text[i]

        if char == '"':
            # Check for escaped quote ('""')
            if in_quotes and i + 1 < len(text) and text[i + 1] == '"':
                current += '""'
                i += 2
                continue
            if in_quotes:
                in_quotes = False
            elif i == 0 or text[i - 1] in (delimiter, "\n"):
                in_quotes = True
            current += char
        elif char == '\n' and not in_quotes:
            # Record boundary
            records.append(current)
            current = ""
        else:
            current += char

        i += 1

    # Append incomplete final record
    records.append(current)
    return records


def _split_plain_records(text: str) -> list[str]:
    """
    Split unquoted records on plain newlines (no quote logic).
    For unquoted tab-separated data where titles may contain stray quotes.

    Returns list where last element is the incomplete trailing record.
    """
    records = text.split('\n')
    # Keep last element even if empty (mirrors _split_quoted_records contract)
    return records


def dedup_new_articles(conn: sqlite3.Connection, article_ids: list[int]) -> None:
    """
    Cluster article_ids against every article seen so far, using simhash_bucket
    (4 bands × 16-bit buckets) to find candidates without re-reading the table.

    Sets dedup_cluster_id by the same rule as dedup_articles, so streaming a
    corpus in batches gives the clusters one batch run would give. Articles that
    were loaded without streaming are added to simhash_bucket and clustered too.
    Passing an article again changes nothing.

    Args:
        conn: Database connection
        article_ids: List of article IDs to cluster
    """
    from stapled.ingest.dedup import _get_band_bits, _join_clusters, _simhash

    if not article_ids:
        return

    unbucketed = conn.execute(
        """SELECT id, body FROM article
           WHERE id NOT IN (SELECT article_id FROM simhash_bucket WHERE band = 0)"""
    ).fetchall()
    for article_id, body in unbucketed:
        h = _simhash(body)
        conn.executemany(
            """INSERT OR IGNORE INTO simhash_bucket (band, bucketkey, article_id)
               VALUES (?, ?, ?)""",
            [(band, _get_band_bits(h, band), article_id) for band in range(4)],
        )

    # One bound value per statement: a batch can exceed SQLite's variable limit.
    hashes: dict[int, int] = {}
    cluster_of: dict[int, int | None] = {}

    def load(article_id: int) -> None:
        if article_id not in hashes:
            body, cluster_id = conn.execute(
                "SELECT body, dedup_cluster_id FROM article WHERE id = ?", (article_id,)
            ).fetchone()
            hashes[article_id] = _simhash(body)
            cluster_of[article_id] = cluster_id

    # Articles loaded without streaming have not been compared with each other yet.
    # Left out, two copies among them could end up in different clusters for good.
    pairs = []
    for article_id in sorted({*article_ids, *(row[0] for row in unbucketed)}):
        load(article_id)
        for band in range(4):
            candidates = conn.execute(
                "SELECT article_id FROM simhash_bucket WHERE band = ? AND bucketkey = ?",
                (band, _get_band_bits(hashes[article_id], band)),
            )
            for (candidate_id,) in candidates.fetchall():
                if candidate_id != article_id:
                    load(candidate_id)
                    pairs.append((article_id, candidate_id))

    _join_clusters(conn, cluster_of, hashes, pairs)


def _init_cursor(conn: sqlite3.Connection, url: str) -> int:
    """Create new cursor row. Returns cursor_id."""
    cursor = conn.execute(
        """INSERT INTO source_cursor (source_url, byte_offset, rows_ingested, done, updated_at)
           VALUES (?, 0, 0, 0, ?)""",
        (url, datetime.now(UTC).replace(tzinfo=None).isoformat()),
    )
    # The id may have belonged to a cursor that train-stream --reset deleted.
    conn.execute("DELETE FROM source_malformed WHERE cursor_id = ?", (cursor.lastrowid,))
    conn.commit()
    return cursor.lastrowid


def _mark_done(conn: sqlite3.Connection, cursor_id: int) -> None:
    """Record that the source is fully ingested."""
    conn.execute(
        "UPDATE source_cursor SET done=1, updated_at=? WHERE id=?",
        (datetime.now(UTC).replace(tzinfo=None).isoformat(), cursor_id),
    )
    conn.commit()


def _update_cursor(
    conn: sqlite3.Connection,
    cursor_id: int,
    byte_offset: int,
    etag: str | None,
    rows_ingested: int,
    rows_malformed: int,
) -> None:
    """Update cursor with byte_offset, etag and the records counted up to there."""
    conn.execute(
        "INSERT OR REPLACE INTO source_malformed (cursor_id, rows_malformed) VALUES (?, ?)",
        (cursor_id, rows_malformed),
    )
    conn.execute(
        """UPDATE source_cursor SET byte_offset=?, etag=?, rows_ingested=?, updated_at=?
           WHERE id=?""",
        (byte_offset, etag, rows_ingested, datetime.now(UTC).replace(tzinfo=None).isoformat(), cursor_id),
    )
    conn.commit()
