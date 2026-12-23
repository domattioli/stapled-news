"""iter_remote_lines against a real HTTP server on 127.0.0.1."""

import csv
import io
import random
import re
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from stapled.db import connect
from stapled.ingest import fakenewsnet, uci
from stapled.ingest.stream import iter_remote_lines


class Site:
    """One served file and the ways its server can behave."""

    def __init__(self):
        self.body = b""
        self.etag = None
        self.ranges = True  # answer Range with 206
        self.if_range = True  # honour If-Range
        self.cut = None  # close the connection after this many body bytes
        self.unavailable = None  # answer this Range with 503
        self.requests = []  # (Range, If-Range) of every request


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.server.site
        byte_range = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        site.requests.append((byte_range, if_range))
        size = len(site.body)
        if byte_range and byte_range == site.unavailable:
            self.send_error(503)
            return

        # RFC 9110 13.1.5: If-Range uses the strong comparison.
        stale = if_range is not None and (if_range != site.etag or if_range.startswith("W/"))
        start, end = 0, size
        if byte_range and site.ranges and not (site.if_range and stale):
            first, last = re.fullmatch(r"bytes=(\d+)-(\d*)", byte_range).groups()
            start = int(first)
            end = min(int(last) + 1, size) if last else size
            if start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self._finish_headers(site, 0)
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end - 1}/{size}")
        else:
            self.send_response(200)
        self._finish_headers(site, end - start)
        payload = site.body[start:end]
        self.wfile.write(payload if site.cut is None else payload[: site.cut])

    def _finish_headers(self, site, length):
        if site.etag:
            self.send_header("ETag", site.etag)
        self.send_header("Content-Length", str(length))
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.site = Site()
    server.site.url = f"http://127.0.0.1:{server.server_port}/data.csv"
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server.site
    server.shutdown()
    server.server_close()


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "stream.db"))
    yield c
    c.close()


def _read(site, conn, batch_bytes=1, max_batches=None, **kwargs):
    """Rows of up to max_batches batches; stops like train_stream --max-batches."""
    rows = []
    for n, batch in enumerate(iter_remote_lines(site.url, batch_bytes, conn, **kwargs)):
        if max_batches is not None and n >= max_batches:
            break
        rows.extend(batch)
    return rows


def _cursor(conn):
    return tuple(conn.execute(
        "SELECT byte_offset, etag, rows_ingested, done FROM source_cursor"
    ).fetchone())


def _csv(rows, newline="\n"):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator=newline)
    writer.writerow(["id", "title"])
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def _dicts(rows):
    return [{"id": str(i), "title": t} for i, t in rows]


def test_multibyte_character_across_read_boundary(site, conn):
    """Reads are 8192 bytes long; a character cut in two must survive."""
    prefix = b"id,title\n1,"
    title = "x" * (8191 - len(prefix)) + "\u2019s caf\u00e9"
    site.body = prefix + title.encode("utf-8") + b"\n2,next\n"
    assert site.body[8191] >= 0x80  # the first byte of the quote ends read 1

    assert _read(site, conn) == _dicts([(1, title), (2, "next")])
    assert _cursor(conn)[0] == len(site.body)


def test_offsets_count_raw_bytes_when_input_is_not_utf8(site, conn):
    """A byte that decodes to U+FFFD is one byte in the file, not three."""
    lines = [b"id,title\n"] + [b"%d,caf\xe9 %d\n" % (i, i) for i in range(6)]
    site.body = b"".join(lines)

    first = _read(site, conn, max_batches=3)
    assert _cursor(conn)[0] == sum(map(len, lines[:4]))
    assert first + _read(site, conn) == _dicts([(i, f"caf\ufffd {i}") for i in range(6)])


OLD = [(i, f"old {i}") for i in range(8)]
NEW = [(i, f"new headline {i}") for i in range(9)]


def _interrupted(site, conn, rows=OLD, batches=3):
    """Read a few one-row batches of the old file, then stop."""
    site.body = _csv(rows)
    assert _read(site, conn, max_batches=batches) == _dicts(rows[:batches])
    assert _cursor(conn)[0] == len(_csv(rows[:batches]))
    site.requests.clear()


@pytest.mark.parametrize("etag", ['"v1"', 'W/"v1"', None])
@pytest.mark.parametrize("ranges", [True, False])
def test_resume_of_unchanged_file_continues(site, conn, etag, ranges):
    """No row twice, none missing, also for weak ETags and without Range support."""
    site.etag, site.ranges = etag, ranges
    _interrupted(site, conn)

    assert _read(site, conn) == _dicts(OLD[3:])
    assert _cursor(conn) == (len(site.body), etag, len(OLD), 1)
    # RFC 9110 13.1.5: a weak ETag must not be sent in If-Range.
    sent = {if_range for _, if_range in site.requests}
    assert sent - {None} == ({etag} if etag == '"v1"' else set())


@pytest.mark.parametrize("weak", ["", "W/"])
@pytest.mark.parametrize("ranges,if_range", [(True, True), (True, False), (False, False)])
def test_resume_of_changed_file_starts_over(site, conn, weak, ranges, if_range):
    site.etag = weak + '"v1"'
    _interrupted(site, conn)
    site.etag, site.ranges, site.if_range = weak + '"v2"', ranges, if_range
    site.body = _csv(NEW)

    assert _read(site, conn) == _dicts(NEW)
    assert _cursor(conn) == (len(site.body), site.etag, len(NEW), 1)


def test_restart_is_stored_before_rows_are_delivered(site, conn):
    """If the consumer dies on the first new batch, the old offset must be gone."""
    site.etag = '"v1"'
    _interrupted(site, conn)
    site.etag, site.body = '"v2"', _csv(NEW)

    assert _read(site, conn, max_batches=0) == []
    assert _cursor(conn) == (0, None, 0, 0)
    assert _read(site, conn) == _dicts(NEW)


def test_nothing_left_to_read_marks_source_done(site, conn):
    """416 on an unchanged file: the last run stopped just before setting done."""
    site.etag, site.body = '"v1"', _csv(OLD)
    _read(site, conn)
    conn.execute("UPDATE source_cursor SET done = 0")

    assert _read(site, conn) == []
    assert _cursor(conn) == (len(site.body), '"v1"', len(OLD), 1)


@pytest.mark.parametrize("etags", [('"v1"', '"v2"'), (None, None)])
def test_shrunken_file_is_read_again(site, conn, etags):
    """416 because the file is now shorter than the stored offset is not 'done'."""
    site.etag = etags[0]
    site.if_range = False
    _interrupted(site, conn, batches=6)
    site.etag, site.body = etags[1], _csv(NEW[:2])

    assert _read(site, conn) == _dicts(NEW[:2])
    assert _cursor(conn) == (len(site.body), etags[1], 2, 1)


def test_failed_header_request_on_resume_is_an_error(site, conn):
    """Without column names every remaining row was dropped and the source closed."""
    site.etag = '"v1"'
    _interrupted(site, conn)
    before = _cursor(conn)
    site.unavailable = "bytes=0-4095"

    with pytest.raises(urllib.error.HTTPError, match="503"):
        _read(site, conn)
    assert _cursor(conn) == before
    site.unavailable = None
    assert _read(site, conn) == _dicts(OLD[3:])


TRICKY = [
    (1, "plain"),
    (2, "Trump\u2019s \u201cbig\u201d plan"),
    (3, 'he said "no", then\nleft'),
    (4, ""),
    (5, "caf\u00e9, \U0001f5f3\ufe0f"),
]


def test_dropped_connection_stores_no_partial_row(site, conn):
    """A read that ends early was taken as the end of the file."""
    site.etag, site.body = '"v1"', _csv(OLD)
    site.cut = len(_csv(OLD[:3])) + 4  # inside "3,old 3"

    rows = []
    with pytest.raises(ConnectionError, match="resume"):
        for batch in iter_remote_lines(site.url, 10_000, conn):
            rows.extend(batch)
    assert rows == _dicts(OLD[:3])
    assert _cursor(conn) == (len(_csv(OLD[:3])), '"v1"', 3, 0)

    site.cut = None
    assert _read(site, conn) == _dicts(OLD[3:])


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("final_newline", [True, False])
def test_dropping_the_connection_at_any_byte_loses_and_repeats_nothing(
    site, conn, newline, final_newline
):
    site.etag, body = '"v1"', _csv(TRICKY, newline)
    site.body = body if final_newline else body[: -len(newline)]
    for cut in range(1, len(site.body)):
        conn.execute("DELETE FROM source_cursor")
        rows = []
        for site.cut in (cut, None):
            try:
                for batch in iter_remote_lines(site.url, 20, conn):
                    rows.extend(batch)
            except ConnectionError:
                pass
        assert rows == _dicts(TRICKY), f"connection dropped after byte {cut}"
        assert _cursor(conn) == (len(site.body), '"v1"', len(TRICKY), 1)


@pytest.mark.parametrize("seed", range(4))
def test_stopping_after_any_batch_loses_and_repeats_nothing(site, conn, seed):
    """Files longer than one 8192-byte read, stopped by the consumer at random."""
    rng = random.Random(seed)
    alphabet = ["a", " ", ",", '"', "\n", "\u2019", "\u00e9", "\U0001f5f3"]
    expected = [
        (i, ("t" + "".join(rng.choices(alphabet, k=rng.randint(0, 60))) + "t"))
        for i in range(400)
    ]
    site.etag, site.body = '"v1"', _csv(expected)
    assert len(site.body) > 2 * 8192

    rows = []
    while not (conn.execute("SELECT MAX(done) FROM source_cursor").fetchone()[0]):
        rows += _read(site, conn, rng.randint(1, 3000), max_batches=rng.randint(1, 4))
    assert rows == _dicts(expected)
    assert _cursor(conn) == (len(site.body), '"v1"', len(expected), 1)


def test_source_without_one_valid_row_is_not_marked_done(site, conn):
    """An HTML error page sent with status 200 closed the source for good."""
    site.body = b"<html>\n" + b"<p>Service unavailable, try later</p>\n" * 5
    for _ in range(2):  # the next run must not turn the failure into success
        with pytest.raises(RuntimeError, match="Malformed record rate"):
            _read(site, conn)
        assert _cursor(conn)[3] == 0

    site.body = _csv(OLD)
    assert _read(site, conn) == _dicts(OLD)


def _with_bad_rows(n, bad):
    """n records with ids 0..n-1; those in bad have a field too many."""
    return b"id,title\n" + b"".join(
        f"{i},title {i}{',extra' if i in bad else ''}\n".encode() for i in range(n)
    )


def test_one_bad_row_in_a_resumed_tail_does_not_block_the_file(site, conn):
    """1 of the last 10 rows is bad, 2 of 1,000 in the file: far below the 1% limit."""
    site.body = _with_bad_rows(1000, {500, 995})
    site.cut = site.body.index(b"\n990,") + 3
    with pytest.raises(ConnectionError):
        _read(site, conn, batch_bytes=2000)
    site.cut = None

    tail = _read(site, conn, batch_bytes=2000)
    assert tail[-1] == {"id": "999", "title": "title 999"}
    assert _cursor(conn)[2:] == (998, 1)


@pytest.mark.parametrize("batch_bytes", [1, 2000, 10**6])
@pytest.mark.parametrize("cut_at", [None, 300, 900])
def test_damaged_file_is_reported_by_every_run(site, conn, batch_bytes, cut_at):
    """5% bad rows. The rows after the cursor alone, or none, would look acceptable."""
    site.body, site.etag = _with_bad_rows(1000, range(0, 1000, 20)), '"damaged"'
    if cut_at:
        site.cut = site.body.index(f"\n{cut_at},".encode()) + 3
        with pytest.raises((ConnectionError, RuntimeError)):
            _read(site, conn, batch_bytes)
        site.cut = None
    for _ in range(3):
        with pytest.raises(RuntimeError, match="Malformed record rate 5.00%"):
            _read(site, conn, batch_bytes)
        assert _cursor(conn)[3] == 0

    # A repaired version starts with a clean record.
    site.body, site.etag = _with_bad_rows(1010, ()), '"repaired"'
    assert len(_read(site, conn, batch_bytes)) == 1010
    assert _cursor(conn)[2:] == (1010, 1)


def test_blank_lines_are_not_malformed_records(site, conn):
    site.body = b"\n" + _csv(OLD) + b"\n\r\n\n"
    assert _read(site, conn) == _dicts(OLD)
    assert _cursor(conn)[3] == 1


def test_byte_order_mark_is_not_part_of_the_first_column_name(site, conn):
    site.etag, site.body = '"v1"', b"\xef\xbb\xbf" + _csv(OLD)
    first = _read(site, conn, max_batches=2)
    assert first + _read(site, conn) == _dicts(OLD)


FNN_ROWS = [(f"http://www.site{i % 3}.com/{i}", f"Headline {i}") for i in range(7)]


def test_stray_quote_does_not_swallow_the_rows_after_it(site, conn):
    """The rest of the file became one bad record: 1 of 200 rows, below the threshold."""
    rows = [[str(i), f"Story {i}"] for i in range(200)]
    rows[150][1] = 'Screen of 5" is enough'
    site.body = ("id,title\n" + "".join(f"{a},{b}\n" for a, b in rows)).encode()
    assert _read(site, conn, batch_bytes=500) == _dicts(rows)


@pytest.mark.parametrize("delimiter", [",", "\t"])
@pytest.mark.parametrize("seed", range(3))
def test_records_are_the_ones_the_csv_module_reads(site, conn, seed, delimiter):
    """Any mix of quotes, delimiters and line breaks, well-formed or not."""
    rng = random.Random(seed)
    text = "".join(
        rng.choice(['"', '""', delimiter, "\n", " ", "a", "b"]) for _ in range(30_000)
    )
    text = f"id{delimiter}title\n" + re.sub(r"\n{2,}", "\n", text) + '"\n1' + delimiter + "end\n"
    expected = [
        [v.strip() for v in row]
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        if len(row) == 2
    ]
    site.body = text.encode()
    got = _read(site, conn, batch_bytes=700, malformed_threshold=1.0, delimiter=delimiter)
    assert len(got) > 100
    assert got == _dicts(expected[1:])


def _titles(conn):
    return [r[0] for r in conn.execute("SELECT title FROM article ORDER BY id")]


@pytest.mark.parametrize("batch_bytes", [1, 100, 100_000])
def test_fakenewsnet_limit_leaves_the_rest_for_the_next_run(
    site, conn, monkeypatch, batch_bytes
):
    site.body = b"news_url,title\n" + b"".join(f"{u},{t}\n".encode() for u, t in FNN_ROWS)
    monkeypatch.setattr(fakenewsnet, "FNN_SOURCES", [("politifact_real", "real", site.url)])
    titles = [t for _, t in FNN_ROWS]

    counts = fakenewsnet.load_fakenewsnet(conn, batch_bytes, limit=2)
    assert _titles(conn) == titles[:2]
    assert counts["articles_loaded"] == 2

    counts = fakenewsnet.load_fakenewsnet(conn, batch_bytes)
    assert _titles(conn) == titles
    assert counts["articles_loaded"] == 5


@pytest.mark.parametrize("batch_bytes", [1, 100, 100_000])
def test_uci_limit_leaves_the_rest_for_the_next_run(site, conn, monkeypatch, batch_bytes):
    titles = [f"Headline {i}" for i in range(7)]
    site.body = "".join(
        f"{i}\t{t}\thttp://site{i}.com/a\tPub\tb\tstory{i}\tsite{i}.com\t1609459200000\n"
        for i, t in enumerate(titles)
    ).encode()
    monkeypatch.setattr(uci, "UCI_URL", site.url)

    uci.load_uci(conn, batch_bytes, limit=2)
    assert _titles(conn) == titles[:2]
    uci.load_uci(conn, batch_bytes)
    assert _titles(conn) == titles
