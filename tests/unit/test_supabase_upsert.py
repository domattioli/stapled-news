"""scripts/supabase_upsert.py against a stand-in for the Supabase REST endpoint."""

import csv
import gzip
import importlib.util
import json
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

KEY = "test-service-key"


class Table(BaseHTTPRequestHandler):
    """Table `headlines` with a unique url; POST ignores rows that exist."""

    def do_POST(self):
        server = self.server
        body = self.rfile.read(int(self.headers["Content-Length"]))
        server.posts.append((self.path, dict(self.headers), json.loads(body)))
        answer = server.answers.pop(0) if server.answers else 201
        if answer == "drop":
            self.connection.close()
            return
        if answer == 201:
            for row in json.loads(body):
                server.table.setdefault(row["url"], row)
        self.send_response(answer)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.send_response(206)
        self.send_header("Content-Range", f"0-0/{len(self.server.table)}")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Table)
    server.table, server.posts, server.answers = {}, [], []
    monkeypatch.setenv("SUPABASE_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", KEY)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def upsert(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "supabase_upsert", pathlib.Path(__file__).parents[2] / "scripts" / "supabase_upsert.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return mod


def _file(tmp_path, n, extra=()):
    path = tmp_path / "rows.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["domain", "title", "url", "seendate", "source"])
        for i in range(n):
            writer.writerow(["a.com", f'“Quoted”, "{i}"', f"http://a.com/{i}", "20260101T000000Z", "rss"])
        writer.writerows(extra)
    return str(path)


@pytest.mark.parametrize("n,sizes", [(0, []), (9, [9]), (10, [10]), (25, [10, 10, 5])])
def test_every_row_is_sent_once_in_batches(server, upsert, tmp_path, n, sizes):
    unusable = [
        ["a.com", "same url", " http://a.com/0 ", "", "rss"],
        ["a.com", "no url", "", "", "rss"],
        ["", "no domain", "http://b.com/1", "", "rss"],
    ]
    path = _file(tmp_path, n, unusable if n else ())
    assert upsert.main([path, "--batch", "10"]) == 0

    assert [len(rows) for _, _, rows in server.posts] == sizes
    assert set(server.table) == {f"http://a.com/{i}" for i in range(n)}
    if n:
        assert server.table["http://a.com/3"] == {
            "domain": "a.com", "title": '“Quoted”, "3"', "url": "http://a.com/3",
            "seendate": "20260101T000000Z", "source": "rss",
        }
        path, headers, _ = server.posts[0]
        assert path == "/rest/v1/headlines?on_conflict=url"
        assert "resolution=ignore-duplicates" in headers["Prefer"]


def test_upload_survives_short_outages(server, upsert, tmp_path):
    server.answers = [201, 503, "drop", 201, 500]
    assert upsert.main([_file(tmp_path, 25), "--batch", "10"]) == 0
    assert len(server.table) == 25
    assert upsert.count(*upsert._env()) == 25


def test_failed_upload_exits_non_zero_without_showing_the_key(server, upsert, tmp_path, capsys):
    """The workflow step fails on this exit code and points to the saved rows."""
    server.answers = [201] + [503] * 4
    with pytest.raises(SystemExit) as stop:
        upsert.main([_file(tmp_path, 25), "--batch", "10"])
    assert "HTTP 503" in stop.value.code
    assert len(server.posts) == 5  # nothing after the failed batch

    # Sending the same file again completes the table.
    assert upsert.main([_file(tmp_path, 25), "--batch", "10"]) == 0
    assert len(server.table) == 25
    out = capsys.readouterr()
    assert KEY not in out.out + out.err + stop.value.code
