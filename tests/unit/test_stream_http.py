"""iter_remote_lines against a real HTTP server on 127.0.0.1."""

import csv
import io
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from stapled.db import connect
from stapled.ingest.stream import iter_remote_lines


class Site:
    """One served file and the ways its server can behave."""

    def __init__(self):
        self.body = b""
        self.etag = None
        self.ranges = True  # answer Range with 206
        self.if_range = True  # honour If-Range
        self.cut = None  # close the connection after this many body bytes
        self.requests = []  # (Range, If-Range) of every request


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.server.site
        byte_range = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        site.requests.append((byte_range, if_range))
        size = len(site.body)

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
    threading.Thread(target=server.serve_forever, daemon=True).start()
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


def test_missing_header_on_resume_is_an_error(site, conn):
    """Without column names every remaining row was dropped and the source closed."""
    site.etag = '"v1"'
    _interrupted(site, conn)
    before = _cursor(conn)
    site.body = b"\n" * before[0] + site.body[before[0]:]  # same ETag, header gone

    with pytest.raises(RuntimeError, match="header"):
        _read(site, conn)
    assert _cursor(conn) == before
